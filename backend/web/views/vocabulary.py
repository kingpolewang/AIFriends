import secrets
from datetime import timedelta
from django.db import transaction, connection
from django.db.models import Count, Exists, F, OuterRef, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from web.models.vocabulary import VocabularyWord, VocabularyProgress, VocabularyRoom, VocabularyMember, VocabularyAnswer
from web.services.vocabulary import (
    MAX_PLAYERS, MODES, TREASURE_DEFAULT_PATH, TREASURE_PATHS, advance_question, answer_data, available_words, current_question,
    finish_boss_if_won, integer, remember as record_recall, room_capacity, room_data,
    round_all_correct, save_answer, start, tick, update_battle, word_data,
)
from web.services import vocabulary_battle as battle, vocabulary_train as train
from web.services.vocabulary_puzzles import PUZZLES


class AuthView(APIView):
    permission_classes = [IsAuthenticated]


class VocabularyCatalogView(AuthView):
    def get(self, request):
        words = VocabularyWord.objects.filter(active=True)
        progress = VocabularyProgress.objects.filter(user=request.user, word__active=True)
        stats = progress.aggregate(studied=Count('id', filter=Q(attempts__gt=0)),
            mastered=Count('id', filter=Q(box__gte=3)), weak=Count('id', filter=Q(box=0, mistakes__gt=0)),
            due=Count('id', filter=Q(attempts__gt=0, due_at__lte=now())),
            attempts=Sum('attempts'), correct=Sum('correct'), favorites=Count('id', filter=Q(favorite=True)))
        return Response({'result': 'success', 'total': words.count(), 'stats': stats,
            'categories': list(words.values('category').annotate(count=Count('id'),
                puzzle_count=Count('id', filter=Q(term__in=PUZZLES.keys()))).order_by('category')),
            'modes': [{'id': key, 'name': value} for key, value in MODES.items() if key != 'orbit'],
            'source': '用户提供词项与 ECDICT 六级标签扩充词，按语料库常用度筛选，可在后台维护；不是官方真题词频排名。'})


class VocabularyWordListView(AuthView):
    def get(self, request):
        try:
            offset = max(0, min(100000, int(request.query_params.get('offset', 0))))
        except (ValueError, TypeError):
            raise ValidationError({'result': '分页参数无效'})
        words = VocabularyWord.objects.filter(active=True)
        query = str(request.query_params.get('q', '')).strip()[:100]
        if query:
            words = words.filter(Q(term__icontains=query) | Q(translation__icontains=query) | Q(hint__icontains=query))
        if request.query_params.get('category'):
            words = words.filter(category=request.query_params['category'])
        progress = VocabularyProgress.objects.filter(user=request.user)
        scope = request.query_params.get('scope', 'all')
        if scope == 'weak':
            words = words.filter(pk__in=progress.filter(box=0, mistakes__gt=0).values('word_id'))
        elif scope == 'due':
            words = words.filter(pk__in=progress.filter(attempts__gt=0, due_at__lte=now()).values('word_id'))
        elif scope == 'favorite':
            words = words.filter(pk__in=progress.filter(favorite=True).values('word_id'))
        rows = list(words.order_by('id')[offset:offset+25])
        prefs = {row.word_id: row for row in progress.filter(word__in=rows)}
        data = []
        for word in rows[:24]:
            pref = prefs.get(word.id)
            data.append({**word_data(word), 'favorite': bool(pref and pref.favorite),
                'attempts': pref.attempts if pref else 0, 'box': pref.box if pref else 0,
                'mistakes': pref.mistakes if pref else 0})
        return Response({'result': 'success', 'words': data, 'has_more': len(rows) > 24})

    @transaction.atomic
    def patch(self, request):
        word_id = integer(request.data.get('word_id'), 1, 2147483647)
        word = get_object_or_404(VocabularyWord, pk=word_id, active=True)
        has_favorite = 'favorite' in request.data
        has_recall = 'remember' in request.data
        if not has_favorite and not has_recall:
            raise ValidationError({'result': '请提供收藏或复习结果'})
        favorite = request.data.get('favorite')
        recall = request.data.get('remember')
        if has_favorite and type(favorite) is not bool:
            raise ValidationError({'result': '收藏参数无效'})
        if has_recall and type(recall) is not bool:
            raise ValidationError({'result': '复习结果无效'})
        if has_recall:
            record_recall(request.user.id, word.id, recall)
        pref, _ = VocabularyProgress.objects.get_or_create(user=request.user, word=word)
        fields = []
        if has_favorite:
            pref.favorite = favorite
            fields.append('favorite')
        if fields:
            pref.save(update_fields=fields)
        return Response({'result': 'success', 'favorite': pref.favorite,
            'progress': {'attempts': pref.attempts, 'correct': pref.correct, 'mistakes': pref.mistakes,
                'box': pref.box, 'due_at': pref.due_at.isoformat()}})


def lock_room(**lookup):
    if connection.vendor == 'sqlite':
        # Acquire SQLite's write reservation before any transactional reads; avoid
        # two polling workers attempting to upgrade a read lock simultaneously.
        VocabularyRoom.objects.filter(**lookup).update(revision=F('revision'))
    return get_object_or_404(VocabularyRoom.objects.select_for_update(), **lookup)


def locked_member(room_id, user):
    room = lock_room(pk=room_id)
    member = get_object_or_404(VocabularyMember, room=room, user=user, active=True)
    seen_at = now()
    if not member.last_seen_at or member.last_seen_at < seen_at - timedelta(seconds=5):
        member.last_seen_at = seen_at
        member.save(update_fields=['last_seen_at'])
    return room, member


class VocabularyRoomListView(AuthView):
    def get(self, request):
        membership = VocabularyMember.objects.filter(room_id=OuterRef('pk'), user=request.user, active=True)
        rooms = VocabularyRoom.objects.annotate(joined=Exists(membership)).filter(
            Q(is_public=True, state='waiting', updated_at__gte=now() - timedelta(hours=6)) |
            Q(joined=True, state__in=['waiting', 'playing']))
        rooms = rooms.select_related('owner').annotate(player_total=Count('members', filter=Q(members__active=True)))
        available = Q(mode='battle', player_total__lt=room_capacity('battle')) | (~Q(mode='battle') & Q(player_total__lt=MAX_PLAYERS))
        return Response({'result': 'success', 'rooms': [{'id': room.id, 'name': room.name, 'code': room.code,
            'owner': room.owner.username, 'mode': room.mode, 'category': room.category, 'rounds': room.rounds,
            'players': room.player_total, 'capacity': room_capacity(room.mode), 'state': room.state,
            'mine': room.owner_id == request.user.id, 'joined': room.joined}
            for room in rooms.filter(available | Q(joined=True)).order_by('-joined', '-updated_at')[:30]]})

    @transaction.atomic
    def post(self, request):
        mode = request.data.get('mode', 'sprint')
        if not isinstance(mode, str) or mode not in MODES:
            raise ValidationError({'result': '游戏模式无效'})
        rounds = integer(request.data.get('rounds', 10), 3, 20)
        seconds = integer(request.data.get('seconds', {'pairs': 60, 'puzzle': 35, 'battle': 25}.get(mode, 25)), 15, 90)
        if mode == 'pairs' and seconds < 45:
            raise ValidationError({'result': '翻牌配对每轮至少45秒'})
        category = str(request.data.get('category') or '')[:40]
        if category and not VocabularyWord.objects.filter(active=True, category=category).exists():
            raise ValidationError({'result': '词汇分类不存在'})
        public = request.data.get('is_public', True)
        if type(public) is not bool:
            raise ValidationError({'result': '房间公开参数无效'})
        start_now = request.data.get('start_now', False)
        if type(start_now) is not bool or (start_now and public):
            raise ValidationError({'result': '单人开练需要不公开的房间'})
        name = str(request.data.get('name') or f'{request.user.username}的词汇小队').strip()
        if not name or len(name) > 80:
            raise ValidationError({'result': '房间名称需为1至80个字符'})
        if VocabularyRoom.objects.filter(owner=request.user, state__in=['waiting','playing'], updated_at__gte=now()-timedelta(hours=6)).count() >= 5:
            raise ValidationError({'result': '最多保留5个进行中的房间，请先删除旧房间'})
        code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))
        while VocabularyRoom.objects.filter(code=code).exists():
            code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))
        room = VocabularyRoom(owner=request.user, name=name, mode=mode, category=category,
            rounds=rounds, seconds=seconds, is_public=public, code=code)
        if not start_now:
            available_words(room)
        room.save()
        VocabularyMember.objects.create(room=room, user=request.user, ready=True)
        if start_now:
            start(room, request.user, solo=True)
        return Response({'result': 'success', 'room': room_data(room, request.user)}, status=201)


class VocabularyJoinView(AuthView):
    @transaction.atomic
    def post(self, request):
        code = str(request.data.get('code') or '').strip().upper()
        room = lock_room(code=code)
        member = room.members.filter(user=request.user).first()
        if not member or not member.active:
            if room.state != 'waiting':
                raise ValidationError({'result': '游戏已开始或结束，请等待房主再来一局'})
            capacity = room_capacity(room.mode)
            if room.members.filter(active=True).count() >= capacity:
                raise ValidationError({'result': f'房间已满，最多{capacity}人'})
            member, _ = VocabularyMember.objects.update_or_create(room=room, user=request.user,
                defaults={'active': True, 'ready': False, 'score': 0, 'combo': 0, 'last_seen_at': now()})
            room.revision += 1
        member.last_seen_at = now(); member.save(update_fields=['last_seen_at'])
        room.updated_at = now(); room.save()
        tick(room)
        return Response({'result': 'success', 'room': room_data(room, request.user)})


class VocabularyRoomDetailView(AuthView):
    @transaction.atomic
    def get(self, request, room_id):
        room, _ = locked_member(room_id, request.user)
        tick(room)
        return Response({'result': 'success', 'room': room_data(room, request.user, request.query_params.get('revision'))})

    @transaction.atomic
    def delete(self, request, room_id):
        room = lock_room(pk=room_id)
        if room.owner_id != request.user.id:
            raise PermissionDenied('只有房主可以删除房间')
        if room.mode == 'battle' and room.state == 'playing' and not room.arena.get('practice'):
            tick(room)
            if room.state == 'playing':
                return Response({'result': '对战进行中，退出房间会判定认输'}, status=409)
        room.delete()
        return Response({'result': 'success'})


class VocabularyControlView(AuthView):
    @transaction.atomic
    def post(self, request, room_id):
        room, member = locked_member(room_id, request.user)
        action = request.data.get('action')
        if action == 'battle':
            return self.battle_action(request, room, member)
        if action == 'train_hint':
            return self.train_hint(request, room, member)
        if action == 'ready' and room.state == 'waiting':
            ready = request.data.get('ready')
            if type(ready) is not bool:
                raise ValidationError({'result': '准备状态无效'})
            member.ready = ready; member.save(update_fields=['ready'])
        elif action == 'leave':
            if room.mode == 'battle' and room.state == 'playing':
                tick(room)
                if room.state == 'playing':
                    battle.forfeit(room.arena, member.user_id)
            member.active = False; member.save(update_fields=['active'])
            if room.owner_id == request.user.id:
                next_member = room.members.filter(active=True).order_by('id').first()
                if not next_member:
                    room.delete()
                    return Response({'result': 'success'})
                room.owner_id = next_member.user_id
        elif action in ('start','rematch','kick'):
            if room.owner_id != request.user.id:
                raise PermissionDenied('只有房主可以执行此操作')
            if action == 'start':
                start(room, request.user)
            elif action == 'rematch':
                if room.state != 'finished':
                    raise ValidationError({'result': '本局结束后才能再来一局'})
                practice = room.arena.get('practice', False)
                room.state = 'waiting'; room.deck = []; room.arena = {}
                room.members.update(ready=False, score=0, combo=0)
                if practice:
                    start(room, request.user, solo=True)
            elif room.state == 'waiting':
                target = integer(request.data.get('user_id'), 1, 2147483647)
                if target == request.user.id:
                    raise ValidationError({'result': '不能移出自己'})
                room.members.filter(user_id=target).update(active=False)
            else:
                raise ValidationError({'result': '仅等待时可以移出玩家'})
        else:
            raise ValidationError({'result': '当前状态不支持此操作'})
        room.revision += 1; room.updated_at = now(); room.save()
        if action == 'leave':
            tick(room)
            return Response({'result': 'success'})
        return Response({'result': 'success', 'room': room_data(room, request.user)})

    def battle_action(self, request, room, member):
        if room.mode != 'battle' or str(request.data.get('game_id', '')) != str(room.game_id):
            return Response({'result': '本局已更新，请重新同步', 'room': room_data(room, request.user)}, status=409)
        action = request.data.get('command')
        direction = request.data.get('direction')
        if not isinstance(action, str) or (action != 'move' and action not in battle.SKILLS):
            raise ValidationError({'result': '操作无效'})
        if action in ('move', 'dash') and (not isinstance(direction, str) or direction not in battle.DIRECTIONS):
            raise ValidationError({'result': '移动方向无效'})
        seq = integer(request.data.get('seq'), 1, 2147483647)
        at = now()
        tick(room, at)
        notice = ''
        if room.state == 'playing':
            hall = room.arena
            changed, notice = battle.command(hall, member.user_id, seq, action, direction, at)
            if changed:
                update_battle(room, at, changed=True)
        return Response({'result': 'success', 'notice': notice, 'room': room_data(room, request.user)})

    def train_hint(self, request, room, member):
        if room.mode != 'train' or str(request.data.get('game_id', '')) != str(room.game_id):
            return Response({'result': '本局已更新，请重新同步', 'room': room_data(room, request.user)}, status=409)
        index = integer(request.data.get('round_index'), 0, 19)
        at = now()
        tick(room, at)
        if room.state != 'playing' or room.reveal_at or index != room.round_index:
            return Response({'result': '此题已结束，请等待同步下一题', 'room': room_data(room, request.user)}, status=409)

        history = train.signal_history(room, member.user_id)
        if str(index) in history:
            return Response({'result': 'success', 'room': room_data(room, request.user)})

        answers = room.answers.filter(game_id=room.game_id, user_id=member.user_id)
        if answers.filter(round_index=index).exists():
            return Response({'result': '本题已作答', 'room': room_data(room, request.user)}, status=409)
        if not train.available_signals(answers.filter(correct=True).count(), history):
            return Response({'result': '道岔提示已用完，答对三题可获得一次', 'room': room_data(room, request.user)}, status=409)

        page = current_question(room)
        target = page['cards'][0]['id']
        wrong_choices = [choice['id'] for choice in page['choices'] if choice['word_id'] != target]
        if not wrong_choices:
            return Response({'result': '本题没有可排除的站台', 'room': room_data(room, request.user)}, status=409)
        history = room.arena.setdefault('train_signals', {}).setdefault(str(member.user_id), {})
        history[str(index)] = secrets.choice(wrong_choices)
        room.revision += 1
        room.updated_at = at
        room.save(update_fields=['arena', 'revision', 'updated_at'])
        return Response({'result': 'success', 'room': room_data(room, request.user)})


class VocabularyAnswerView(AuthView):
    @transaction.atomic
    def post(self, request, room_id):
        room, member = locked_member(room_id, request.user)
        game_id = str(request.data.get('game_id') or '')
        index = integer(request.data.get('round_index'), 0, 2147483647 if room.mode == 'battle' else 19)
        word_id = integer(request.data.get('word_id'), 1, 2147483647)
        if game_id != str(room.game_id):
            return Response({'result': '本局已更新，请重新同步'}, status=409)
        # Repeated HTTP requests and reconnect retries never award points twice.
        existing = room.answers.filter(game_id=room.game_id, user=request.user, round_index=index, word_id=word_id).first()
        at = now()
        tick(room, at)
        if existing:
            return Response({'result': 'success', 'room': room_data(room, request.user), 'answer': answer_data(existing)})
        page = current_question(room)
        if room.state != 'playing' or room.reveal_at or index != room.round_index or page is None:
            return Response({'result': '此题已结束，请等待同步下一题', 'room': room_data(room, request.user)}, status=409)
        card = next((card for card in page['cards'] if card['id'] == word_id), None)
        if not card:
            raise ValidationError({'result': '题目不存在'})
        skip = request.data.get('skip', False)
        if type(skip) is not bool:
            raise ValidationError({'result': '跳过参数无效'})
        path = None
        if room.mode == 'treasure':
            path = TREASURE_DEFAULT_PATH if skip else request.data.get('path', TREASURE_DEFAULT_PATH)
            if not isinstance(path, str) or path not in TREASURE_PATHS:
                raise ValidationError({'result': '请选择可用的探险路线'})
        choice_id, piece_ids = None, None
        if not skip and room.mode == 'puzzle':
            puzzle = page['puzzle']
            piece_ids = request.data.get('piece_ids')
            allowed = {piece['id'] for piece in puzzle['pieces']}
            if (not isinstance(piece_ids, list) or len(piece_ids) != len(puzzle['solution']) or
                    any(type(item) is not int or item not in allowed for item in piece_ids) or len(set(piece_ids)) != len(piece_ids)):
                raise ValidationError({'result': '请选足不重复的释义片段'})
        elif not skip:
            choice_id = integer(request.data.get('choice_id'), 0, 3)
            if room.mode == 'train' and choice_id == train.signal_history(room, member.user_id).get(str(index)):
                return Response({'result': '这个站台已被道岔提示排除', 'room': room_data(room, request.user)}, status=409)
        answer = save_answer(room, member, card, choice_id, at, piece_ids=piece_ids, adventure_path=path)
        room.updated_at = now(); room.save()
        if not finish_boss_if_won(room, now()):
            tick(room)
            if room.reveal_at and round_all_correct(room):
                # All-correct rounds advance immediately; a wrong answer remains visible for two seconds.
                advance_question(room, now())
        return Response({'result': 'success', 'room': room_data(room, request.user), 'answer': answer_data(answer)})
