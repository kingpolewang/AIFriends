"""Discussion control is shared through the database across Gunicorn workers.

The upstream reader uses a bounded queue so a pause cannot grow an unlimited
buffer. Cancellation never waits for a stalled model HTTP request to return.
"""
import queue
import threading
import time
from datetime import timedelta

from django.utils.timezone import now
from web.models.collaboration import MultiAgentRun

ACTIVE_STATUSES = ('running', 'paused')


def run_info(run, user):
    if not run:
        return None
    return {'id': str(run.id), 'status': run.status, 'current_speaker': run.current_speaker,
            'initiator_id': run.initiator.user_id,
            'can_control': bool(user.is_staff or run.initiator.user_id == user.id or run.room.owner.user_id == user.id)}


def active_run(room):
    return room.runs.filter(status__in=ACTIVE_STATUSES, lease_expires_at__gt=now()).select_related('initiator', 'room__owner').first()


def expire_runs(room):
    expired = room.runs.filter(status__in=ACTIVE_STATUSES, lease_expires_at__lte=now())
    ids = list(expired.values_list('id', flat=True))
    if ids:
        expired.update(status='stopped', finished_at=now(), updated_at=now())
        room.messages.filter(run_id__in=ids, status='streaming').update(status='interrupted')


class DiscussionStopped(Exception):
    pass


class RunController:
    def __init__(self, run):
        self.run = run
        self.cached_status = run.status
        self.last_check = 0
        self.last_heartbeat = time.monotonic()
        self.announced_status = None

    def status(self, force=False):
        clock = time.monotonic()
        if force or clock - self.last_check >= .2:
            self.cached_status = MultiAgentRun.objects.filter(pk=self.run.id).values_list('status', flat=True).first() or 'stopped'
            self.last_check = clock
        if clock - self.last_heartbeat >= 10:
            MultiAgentRun.objects.filter(pk=self.run.id, status__in=ACTIVE_STATUSES).update(updated_at=now(), lease_expires_at=now() + timedelta(seconds=120))
            self.last_heartbeat = clock
        return self.cached_status

    def finish(self, status):
        source = ('running',) if status == 'completed' else ACTIVE_STATUSES
        return MultiAgentRun.objects.filter(pk=self.run.id, status__in=source).update(status=status, finished_at=now(), updated_at=now())

    def wait(self, force=False):
        heartbeat = 0
        while True:
            status = self.status(force=force)
            force = False
            if status not in ACTIVE_STATUSES:
                raise DiscussionStopped()
            if status != self.announced_status:
                yield ('state', status)
                self.announced_status = status
            if status == 'running':
                return
            if time.monotonic() - heartbeat > 2:
                yield ('heartbeat', None)
                heartbeat = time.monotonic()
            time.sleep(.1)


class UpstreamPump:
    def __init__(self, source):
        self.source = source
        self.items = queue.Queue(maxsize=16)
        self.cancelled = threading.Event()
        self.response = None
        self.thread = threading.Thread(target=self._read, name='multi-agent-upstream', daemon=True)
        self.thread.start()

    def _put(self, item):
        while not self.cancelled.is_set():
            try:
                self.items.put(item, timeout=.1)
                return
            except queue.Full:
                continue

    def _read(self):
        iterator = None
        try:
            if self.cancelled.is_set():
                return
            iterator, self.response = self.source()
            if self.cancelled.is_set():
                return
            for delta in iterator:
                if self.cancelled.is_set():
                    break
                self._put(('delta', delta))
            self._put(('end', None))
        except Exception as exc:
            self._put(('error', exc))
        finally:
            if iterator is not None and hasattr(iterator, 'close'):
                iterator.close()
            if self.response is not None:
                self.response.close()

    def events(self, controller):
        heartbeat = 0
        while True:
            yield from controller.wait()
            try:
                kind, value = self.items.get(timeout=.2)
            except queue.Empty:
                if time.monotonic() - heartbeat > 2:
                    yield ('heartbeat', None)
                    heartbeat = time.monotonic()
                continue
            if kind == 'error':
                raise value
            if kind == 'end':
                # A pause acknowledged just before EOF must still wait for
                # resume before the speaker/round is marked as finished.
                yield from controller.wait(force=True)
                return
            yield kind, value

    def close(self):
        self.cancelled.set()
        if self.response is not None:
            # Closing a raw response may contend with a read lock; keep it off
            # the request thread so the discussion stops promptly regardless.
            threading.Thread(target=self.response.close, name='multi-agent-close', daemon=True).start()
