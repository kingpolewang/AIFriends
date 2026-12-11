from datetime import timedelta
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from django.apps import apps
from django.db import connection
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils.timezone import now
from django.db.models import Sum
from rest_framework.test import APIRequestFactory, force_authenticate
from web.models.vocabulary import VocabularyWord, VocabularyProgress, VocabularyRoom, VocabularyMember, VocabularyAnswer
from web.views.vocabulary import (VocabularyCatalogView, VocabularyWordListView, VocabularyRoomListView,
    VocabularyJoinView, VocabularyRoomDetailView, VocabularyControlView, VocabularyAnswerView)


class VocabularyTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = User.objects.create_user('词汇队长')
        self.friend = User.objects.create_user('小伙伴')
        self.other = User.objects.create_user('陌生人')

    def call(self, view, method='get', data=None, user=None, room=None, anonymous=False):
        request = getattr(self.factory, method)('/api/vocabulary/', data or {}, format='json')
        if not anonymous:
            force_authenticate(request, user=user or self.owner)
        return view.as_view()(request, **({'room_id': room.id} if room else {}))

    def create(self, **params):
        response = self.call(VocabularyRoomListView, 'post', {'rounds': 5, **params})
        self.assertEqual(response.status_code, 201, response.data)
        return VocabularyRoom.objects.get(pk=response.data['room']['id'])

    def control(self, room, action, user=None, **params):
        return self.call(VocabularyControlView, 'post', {'action': action, **params}, user=user, room=room)

    def join(self, room, user=None):
        return self.call(VocabularyJoinView, 'post', {'code': room.code.lower()}, user=user or self.friend)

    def answer(self, room, user=None, card=None, wrong=False, **overrides):
        room.refresh_from_db()
        page = room.deck[room.round_index]
        card = card or page['cards'][0]
        choice = next(choice for choice in page['choices'] if (choice['word_id'] != card['id'] if wrong else choice['word_id'] == card['id']))
        return self.call(VocabularyAnswerView, 'post', {'game_id': str(room.game_id), 'round_index': room.round_index,
            'word_id': card['id'], 'choice_id': choice['id'], **overrides}, user=user, room=room)

    def test_seed_and_catalog_have_real_entries_and_no_fake_thousand_claim(self):
        response = self.call(VocabularyCatalogView)
        self.assertGreater(response.data['total'], 250)
        self.assertEqual(VocabularyWord.objects.filter(term='undermine').count(), 1)
        self.assertTrue(VocabularyWord.objects.filter(term='without getting tied up').exists())
        for word in VocabularyWord.objects.all():
            self.assertLessEqual(len(word.term), 255)
            self.assertTrue(word.translation)
        self.assertIn('不是官方', response.data['source'])

    def test_expansion_covers_all_original_terms_and_requested_collocations(self):
        path = Path(__file__).resolve().parent / 'data'
        original = [line.split('|', 4)[2] for line in (path / 'cet6_seed_v1.txt').read_text(encoding='utf-8').splitlines()
                    if line and not line.startswith('#')]
        terms = set(VocabularyWord.objects.values_list('term', flat=True))
        self.assertTrue(set(original).issubset(terms))
        requested = {'validate','self-regulate','double down on','over-identifying with','entertain','forging',
            'recipients','craving','being fully present','outright','perpetual','as though','not the other way around',
            'as means to ends that are not ours','endorse','skeptical','corroborate','attribute to','repercussion',
            'resilience','scrutinize','discrepancy','alleviate','governance','algorithm','data privacy','biodiversity',
            'supply chain','hypothesis','peer review','notwithstanding','provided that','subject to',
            'without doing','take into account','in such a way that','tell whether','fight-or-flight','unsolicited advice',
            'regard A as B','relish doing','refrain from doing','indifferent to','demonstrate','complain','forge'}
        self.assertTrue(requested.issubset(terms), requested - terms)
        self.assertEqual(len(terms), 1319)

    def test_frozen_expansion_is_valid_unique_and_contains_1000_referenced_core_words(self):
        path = Path(__file__).resolve().parent / 'data' / 'cet6_seed_v2.json'
        payload = json.loads(path.read_text(encoding='utf-8'))
        rows = payload['words']
        core = [word for word in rows if 'reference' in word]
        self.assertEqual(len(core), 1000)
        self.assertEqual(len(rows), 1059)
        self.assertEqual(len({word['term'].casefold() for word in rows}), len(rows))
        for word in rows:
            self.assertLessEqual(len(word['term']), 255)
            self.assertLessEqual(len(word['translation']), 600)
            self.assertTrue(word['translation'])
            self.assertNotIn('\\n', word['translation'])
            self.assertNotIn('[网络]', word['translation'])
        self.assertEqual([word['reference']['frq'] for word in core], sorted(word['reference']['frq'] for word in core))
        self.assertIn('语料库', payload['source']['notice'])

    def test_expansion_reruns_preserve_edited_words_disabled_flags_and_progress(self):
        word = VocabularyWord.objects.get(term='environmental')
        word.term = word.term.upper(); word.translation = '管理员修改后的译文'; word.active = False
        word.category = '自定义分类'; word.save()
        progress = VocabularyProgress.objects.create(user=self.owner, word=word, attempts=5, correct=4, mistakes=1, box=2, favorite=True)
        total = VocabularyWord.objects.count()
        seed = importlib.import_module('web.migrations.0030_expand_vocabulary_v2').seed_words
        for _ in range(2):
            seed(apps, SimpleNamespace(connection=connection))
        self.assertEqual(VocabularyWord.objects.count(), total)
        word.refresh_from_db(); progress.refresh_from_db()
        self.assertEqual(word.translation, '管理员修改后的译文')
        self.assertFalse(word.active)
        self.assertEqual(word.category, '自定义分类')
        self.assertEqual((progress.attempts,progress.correct,progress.box,progress.favorite), (5,4,2,True))

    def test_requires_login(self):
        response = self.call(VocabularyRoomListView, anonymous=True)
        self.assertIn(response.status_code, (401,403))

    def test_search_favorite_pagination_and_user_isolation(self):
        word = VocabularyWord.objects.get(term='entertain')
        data = self.call(VocabularyWordListView, data={'q': 'entertain'}).data
        self.assertEqual(data['words'][0]['id'], word.id)
        self.assertEqual(self.call(VocabularyWordListView, data={'q': '娱乐想法'}).data['words'], [])
        self.assertEqual(self.call(VocabularyWordListView, 'patch', {'word_id': word.id, 'favorite': True}).status_code, 200)
        self.assertEqual(len(self.call(VocabularyWordListView, data={'scope':'favorite'}).data['words']), 1)
        self.assertEqual(self.call(VocabularyWordListView, data={'scope':'favorite'}, user=self.friend).data['words'], [])
        self.assertEqual(self.call(VocabularyWordListView, data={'offset':'bad'}).status_code, 400)
        self.assertEqual(len(self.call(VocabularyWordListView).data['words']), 24)

    def test_validation(self):
        for params in [{'mode':'bad'}, {'mode':[]}, {'rounds':1000}, {'rounds':True}, {'seconds':1}, {'category':'不存在'}, {'is_public':'yes'}, {'mode':'pairs','seconds':25}, {'mode':'pairs','category':'长句精读','seconds':60}]:
            self.assertEqual(self.call(VocabularyRoomListView, 'post', params).status_code, 400, params)

    def test_private_rooms_hidden_and_capacity(self):
        room = self.create(is_public=False)
        self.assertEqual(self.call(VocabularyRoomListView, user=self.friend).data['rooms'], [])
        self.assertEqual(self.join(room).status_code, 200)
        for index in range(6):
            person = User.objects.create_user(f'player-{index}')
            self.assertEqual(self.join(room, person).status_code, 200)
        self.assertEqual(self.join(room, self.other).status_code, 400)
        rooms = self.call(VocabularyRoomListView, user=self.friend).data['rooms']
        self.assertEqual([(entry['id'], entry['players'], entry['joined'], entry['mine']) for entry in rooms],
                         [(room.id, 8, True, False)])
        self.assertEqual(self.call(VocabularyRoomListView, user=self.other).data['rooms'], [])

    def test_ready_owner_permissions_and_reconnect(self):
        room = self.create()
        self.join(room)
        self.assertEqual(self.control(room, 'start').status_code, 400)
        self.assertEqual(self.control(room, 'start', self.friend).status_code, 403)
        self.control(room, 'ready', self.friend, ready=True)
        self.assertEqual(self.control(room, 'start').status_code, 200)
        self.assertEqual(self.join(room).status_code, 200)
        self.assertEqual(self.join(room, self.other).status_code, 400)
        self.assertEqual(self.call(VocabularyRoomDetailView, 'delete', user=self.friend, room=room).status_code, 403)
        self.assertEqual(self.call(VocabularyRoomDetailView, room=room, user=self.other).status_code, 404)

    def test_question_hides_answers_and_duplicate_submission_is_idempotent(self):
        room = self.create()
        self.join(room)
        self.control(room, 'ready', self.friend, ready=True)
        self.control(room, 'start')
        response = self.call(VocabularyRoomDetailView, room=room)
        data = response.data['room']
        self.assertNotIn('deck', data)
        self.assertNotIn('translation', data['question']['cards'][0])
        self.assertNotIn('word_id', data['question']['choices'][0])
        self.assertEqual(data['review'], [])
        first = self.answer(room)
        score = first.data['room']['players'][0]['score']
        self.assertGreaterEqual(score, 100)
        self.assertLessEqual(score, 180)
        self.assertTrue(first.data['room']['answers'][0]['correct'])
        self.assertTrue(first.data['answer']['correct'])
        self.assertTrue(first.data['room']['review'][0]['translation'])
        again = self.answer(room, wrong=True)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(VocabularyAnswer.objects.filter(room=room).count(), 1)
        self.assertEqual(VocabularyProgress.objects.get(user=self.owner).attempts, 1)
        self.assertEqual(again.data['room']['players'][0]['score'], score)

    def test_timeouts_are_wrong_once_and_late_answers_rejected(self):
        room = self.create()
        self.control(room, 'start')
        VocabularyRoom.objects.filter(pk=room.pk).update(round_started_at=now()-timedelta(seconds=30))
        response = self.answer(room)
        self.assertEqual(response.status_code, 409)
        progress = VocabularyProgress.objects.get(user=self.owner)
        self.assertEqual((progress.attempts,progress.correct,progress.box), (1,0,0))
        self.call(VocabularyRoomDetailView, room=room)
        progress.refresh_from_db(); self.assertEqual(progress.attempts, 1)

    def test_two_players_reveal_together_and_next_round_is_server_controlled(self):
        room = self.create()
        self.join(room); self.control(room, 'ready', self.friend, ready=True); self.control(room, 'start')
        first = self.answer(room, wrong=True)
        self.assertFalse(first.data['room']['question']['revealing'])
        second = self.answer(room, user=self.friend)
        self.assertTrue(second.data['room']['question']['revealing'])
        self.assertTrue(second.data['answer']['correct'])
        VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now()-timedelta(seconds=5))
        data = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(data['round_index'], 1)
        self.assertEqual(data['answers'], [])
        unchanged = self.call(VocabularyRoomDetailView, data={'revision':data['revision']}, room=room).data['room']
        self.assertTrue(unchanged['unchanged'])
        self.assertNotIn('question', unchanged)

    def test_pairs_grade_each_word_once_without_exposing_internal_mapping(self):
        room = self.create(mode='pairs', seconds=60)
        self.control(room, 'start'); room.refresh_from_db()
        cards = room.deck[0]['cards']
        self.assertEqual(len(cards), 4)
        for index, card in enumerate(cards):
            response = self.answer(room, card=card, wrong=index == 0)
            self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['room']['question']['revealing'])
        self.assertEqual(VocabularyAnswer.objects.filter(room=room).count(), 4)
        self.assertEqual(VocabularyProgress.objects.filter(user=self.owner).count(), 4)
        self.assertEqual(VocabularyProgress.objects.filter(user=self.owner, mistakes=1).count(), 1)

    def test_stale_game_or_invalid_choice_cannot_score(self):
        room = self.create(); self.control(room, 'start')
        self.assertEqual(self.answer(room, game_id='stale').status_code, 409)
        self.assertEqual(self.answer(room, choice_id=99).status_code, 400)
        self.assertEqual(self.answer(room, word_id=2147483647).status_code, 400)
        self.assertEqual(VocabularyAnswer.objects.count(), 0)

    def test_puzzle_grades_ordered_pieces_without_revealing_solution_to_other_players(self):
        room = self.create(mode='puzzle')
        self.join(room)
        self.control(room, 'ready', self.friend, ready=True)
        data = self.control(room, 'start').data['room']
        room.refresh_from_db()
        self.assertEqual(data['mode'], 'puzzle')
        page = room.deck[0]['puzzle']
        self.assertEqual(set(data['question']['puzzle']), {'pieces', 'size'})
        self.assertFalse(data['review'])
        card = data['question']['cards'][0]
        body = {'game_id': str(room.game_id), 'round_index': 0, 'word_id': card['id']}
        solution = page['solution']
        invalid = self.call(VocabularyAnswerView, 'post', {**body, 'piece_ids': [solution[0]] * len(solution)}, room=room)
        self.assertEqual(invalid.status_code, 400)
        right = self.call(VocabularyAnswerView, 'post', {**body, 'piece_ids': solution}, room=room).data['room']
        self.assertTrue(right['answers'][0]['correct'])
        self.assertTrue(right['review'][0]['puzzle_translation'])
        self.assertFalse(right['question']['revealing'])
        friend_state = self.call(VocabularyRoomDetailView, user=self.friend, room=room).data['room']
        self.assertFalse(friend_state['review'])
        wrong = self.call(VocabularyAnswerView, 'post', {**body, 'piece_ids': solution[::-1]}, user=self.friend, room=room).data['room']
        self.assertFalse(wrong['answers'][0]['correct'])
        self.assertTrue(wrong['question']['revealing'])
        self.assertEqual(VocabularyProgress.objects.get(user=self.friend, word_id=card['id']).mistakes, 1)

    def test_solo_start_is_atomic_and_skip_records_a_single_mistake(self):
        rejected = self.call(VocabularyRoomListView, 'post', {'start_now': True, 'mode': 'puzzle', 'category': '经济与市场'})
        self.assertEqual(rejected.status_code, 400)
        created = self.call(VocabularyRoomListView, 'post', {'start_now': True, 'mode': 'puzzle', 'is_public': False})
        self.assertEqual(created.status_code, 201)
        data = created.data['room']
        self.assertEqual(data['state'], 'playing')
        room = VocabularyRoom.objects.get(pk=data['id'])
        word_id = data['question']['cards'][0]['id']
        payload = {'game_id': data['game_id'], 'round_index': 0, 'word_id': word_id, 'skip': True}
        for _ in range(2):
            response = self.call(VocabularyAnswerView, 'post', payload, room=room)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.data['room']['answers'][0]['correct'])
        self.assertEqual(VocabularyProgress.objects.get(user=self.owner, word_id=word_id).mistakes, 1)

    def battle_control(self, room, command, seq, user=None, **fields):
        room.refresh_from_db()
        payload = {'game_id': str(room.game_id), 'command': command, 'seq': seq, **fields}
        return self.control(room, 'battle', user=user, **payload)

    def start_duel(self):
        room = self.create(mode='battle')
        self.join(room)
        self.control(room, 'ready', user=self.friend, ready=True)
        self.assertEqual(self.control(room, 'start').status_code, 200)
        room.refresh_from_db()
        return room

    def test_duel_caps_players_and_first_correct_alone_gets_bonus(self):
        room = self.create(mode='battle')
        self.assertEqual(self.control(room, 'start').status_code, 400)
        self.assertEqual(self.join(room).status_code, 200)
        self.assertEqual(self.join(room, user=self.other).status_code, 400)
        self.control(room, 'ready', user=self.friend, ready=True)
        self.control(room, 'start')
        first = self.answer(room, user=self.friend).data['room']['arena']
        self.assertEqual(first['first_id'], self.friend.id)
        friend = next(player for player in first['fighters'] if player['id'] == self.friend.id)
        self.assertEqual((friend['xp'], friend['energy'], friend['level'], friend['max_hp']), (2, 2, 1, 150))
        self.answer(room, user=self.friend)  # A retried answer cannot grant experience twice.
        next_question = self.answer(room).data['room']
        self.assertEqual(next_question['round_index'], 1)
        second = next_question['arena']
        self.assertIsNone(second['first_id'])
        players = {player['id']: player for player in second['fighters']}
        self.assertEqual((players[self.owner.id]['xp'], players[self.friend.id]['xp']), (1, 2))
        self.assertNotIn('ready_at', players[self.friend.id])

    def test_duel_can_start_as_soon_as_the_opponent_joins(self):
        room = self.create(mode='battle')
        self.join(room)
        response = self.control(room, 'start')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['room']['state'], 'playing')
        self.assertIsNotNone(response.data['room']['question'])
        self.assertIsNone(response.data['room']['rounds'])

    def test_public_arena_state_accepts_legacy_arena_without_final_at(self):
        from web.services import vocabulary_battle as battle
        arena = battle.new_arena([self.owner.id, self.friend.id], now())
        arena.pop('final_at')
        state = battle.public_state(arena, self.owner.id, 0)
        self.assertIsNone(state['final_at'])

    def test_solo_battle_returns_the_next_question_with_the_answer_response(self):
        response = self.call(VocabularyRoomListView, 'post', {'mode':'battle', 'start_now':True, 'is_public':False})
        room = VocabularyRoom.objects.get(pk=response.data['room']['id'])
        first = response.data['room']['question']
        card = first['cards'][0]
        choice = next(item for item in room.deck[0]['choices'] if item['word_id'] == card['id'])
        answer = self.call(VocabularyAnswerView, 'post', {
            'game_id': response.data['room']['game_id'], 'round_index': 0,
            'word_id': card['id'], 'choice_id': choice['id']}, room=room)
        data = answer.data['room']
        self.assertEqual(data['round_index'], 1)
        self.assertFalse(data['question']['revealing'])
        self.assertNotEqual(data['question']['cards'][0]['id'], card['id'])

    def test_duel_movement_range_energy_cooldown_and_knockout(self):
        room = self.start_duel()
        before = room.arena['fighters'][0]['x']
        self.battle_control(room, 'move', 1, direction='right')
        self.battle_control(room, 'move', 1, direction='right')
        room.refresh_from_db()
        self.assertEqual(room.arena['fighters'][0]['x'], before + 1)
        locked = self.battle_control(room, 'pulse', 2).data
        self.assertIn('解锁', locked['notice'])
        self.answer(room)
        distant = self.battle_control(room, 'strike', 2).data
        self.assertIn('范围', distant['notice'])
        self.assertEqual(distant['room']['arena']['fighters'][0]['energy'], 2)
        room.refresh_from_db()
        player, enemy = room.arena['fighters']
        enemy['x'] = player['x'] + 1
        enemy['hp'] = 30
        room.save(update_fields=['arena'])
        hit = self.battle_control(room, 'strike', 3).data['room']['arena']
        self.assertEqual((hit['fighters'][0]['energy'], hit['fighters'][1]['hp']), (1, 13))
        self.battle_control(room, 'strike', 3)
        cooldown = self.battle_control(room, 'strike', 4).data
        self.assertEqual(cooldown['notice'], '技能冷却中')
        self.assertEqual(cooldown['room']['arena']['fighters'][1]['hp'], 13)
        room.refresh_from_db()
        room.arena['fighters'][0]['ready_at']['strike'] = 0
        room.save(update_fields=['arena'])
        end = self.battle_control(room, 'strike', 5).data['room']
        self.assertEqual(end['state'], 'finished')
        self.assertEqual(end['arena']['result'], {'winner_id': self.owner.id, 'reason': 'ko'})
        self.assertIsNone(end['question'])

    def test_battle_is_endless_until_knockout_or_forfeit_and_practice_rematches(self):
        duel = self.start_duel()
        self.assertEqual(self.call(VocabularyRoomDetailView, 'delete', room=duel).status_code, 409)
        self.control(duel, 'leave', user=self.friend)
        result = self.call(VocabularyRoomDetailView, room=duel).data['room']['arena']['result']
        self.assertEqual(result, {'winner_id': self.owner.id, 'reason': 'forfeit'})
        response = self.call(VocabularyRoomListView, 'post', {'mode':'battle', 'start_now':True, 'is_public':False})
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data['room']
        self.assertEqual(data['state'], 'playing')
        self.assertIsNotNone(data['question'])
        self.assertIsNone(data['rounds'])
        self.assertIsNone(data['arena']['final_at'])
        room = VocabularyRoom.objects.get(pk=data['id'])
        self.assertEqual(data['arena']['fighters'][1]['id'], 0)
        room.arena['bot_at'] = 0
        room.save(update_fields=['arena'])
        updated = self.call(VocabularyRoomDetailView, room=room).data['room']['arena']
        self.assertLess(updated['fighters'][1]['x'], data['arena']['fighters'][1]['x'])
        room.refresh_from_db()
        old_word_id = data['question']['cards'][0]['id']
        room.round_index = len(room.deck) - 1
        room.reveal_at = now() - timedelta(seconds=5)
        room.save(update_fields=['round_index','reveal_at'])
        next_round = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(next_round['state'], 'playing')
        self.assertIsNone(next_round['rounds'])
        self.assertEqual(next_round['round_index'], 1)
        self.assertNotEqual(next_round['question']['cards'][0]['id'], old_word_id)
        room.refresh_from_db()
        room.arena['fighters'][0]['hp'] = 0
        room.save(update_fields=['arena'])
        finish = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(finish['arena']['result'], {'winner_id': 0, 'reason': 'ko'})
        rematch = self.control(room, 'rematch').data['room']
        self.assertEqual(rematch['state'], 'playing')
        self.assertNotEqual(rematch['game_id'], data['game_id'])
        self.assertEqual(rematch['arena']['fighters'][0]['xp'], 0)

    def test_guard_reduces_ranged_damage_and_pulse_costs_energy(self):
        room = self.start_duel()
        player, opponent = room.arena['fighters']
        player.update(level=3, energy=3, x=3)
        opponent.update(level=4, energy=2, x=6)
        room.save(update_fields=['arena'])
        guard = self.battle_control(room, 'guard', 1, user=self.friend).data['room']['arena']
        self.assertEqual(guard['events'][-1]['kind'], 'guard')
        hit = self.battle_control(room, 'pulse', 1).data['room']['arena']
        self.assertEqual((hit['fighters'][0]['energy'], hit['fighters'][1]['hp']), (1, 141))
        self.assertEqual(hit['events'][-1]['value'], 9)

    def test_heal_and_nova_skills_use_energy_cooldowns_and_events(self):
        room = self.start_duel()
        player, enemy = room.arena['fighters']
        player.update(level=4, energy=7, hp=55, x=4)
        enemy['x'] = 7
        room.save(update_fields=['arena'])
        healed = self.battle_control(room, 'heal', 1).data['room']['arena']
        self.assertEqual((healed['fighters'][0]['hp'], healed['fighters'][0]['energy']), (75, 4))
        self.assertEqual(healed['events'][-1]['kind'], 'heal')
        blasted = self.battle_control(room, 'nova', 2).data['room']['arena']
        self.assertEqual((blasted['fighters'][0]['energy'], blasted['fighters'][1]['hp']), (0, 108))
        self.assertEqual(blasted['events'][-1]['kind'], 'nova')

    def test_departure_transfers_owner_and_delete_preserves_progress(self):
        room = self.create(); self.join(room)
        self.control(room, 'ready', self.friend, ready=True); self.control(room, 'start'); self.answer(room)
        self.assertEqual(self.control(room, 'leave').status_code, 200)
        room.refresh_from_db(); self.assertEqual(room.owner_id, self.friend.id)
        self.assertEqual(self.call(VocabularyRoomDetailView, room=room).status_code, 404)
        self.call(VocabularyRoomDetailView, 'delete', room=room, user=self.friend)
        self.assertFalse(VocabularyRoom.objects.filter(pk=room.id).exists())
        self.assertEqual(VocabularyProgress.objects.filter(user=self.owner).count(), 1)

    def test_finish_boss_and_rematch_keep_memory_but_replace_temporary_answers(self):
        room = self.create(mode='boss', rounds=3); self.control(room, 'start')
        old_game = None
        for _ in range(3):
            response = self.answer(room); old_game = response.data['room']['game_id']
        data = response.data['room']
        self.assertEqual(data['state'], 'finished')
        self.assertTrue(data['team']['won'])
        self.assertEqual(data['summary'], {'answered':3,'correct':3})
        self.control(room, 'rematch'); self.control(room, 'start'); room.refresh_from_db()
        self.assertNotEqual(str(room.game_id), old_game)
        self.assertEqual(room.answers.count(), 0)
        self.assertEqual(VocabularyProgress.objects.filter(user=self.owner).aggregate(total=Sum('attempts'))['total'], 3)

    def test_boss_healing_caps_immediately_and_unanimous_answers_combo(self):
        room = self.create(mode='boss', rounds=5)
        self.join(room)
        self.control(room, 'ready', self.friend, ready=True)
        self.control(room, 'start')

        missed = self.answer(room, wrong=True).data['room']['team']
        self.assertEqual(missed['health'], missed['max_hp'])
        self.assertEqual(missed['last_event']['kind'], 'heal')
        self.assertEqual(missed['last_event']['delta'], 0)
        hit = self.answer(room, user=self.friend).data['room']['team']
        self.assertAlmostEqual(hit['health'], hit['max_hp'] - hit['damage_per_hit'], places=1)
        self.assertEqual(hit['combos'], 0)

        VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now() - timedelta(seconds=5))
        self.call(VocabularyRoomDetailView, room=room)
        before_combo = self.answer(room).data['room']['team']
        response = self.answer(room, user=self.friend).data
        after_combo = response['room']['team']
        self.assertEqual(response['room']['round_index'], 2)
        self.assertTrue(response['answer']['correct'])
        self.assertEqual(after_combo['combos'], 1)
        self.assertEqual(after_combo['last_event']['kind'], 'combo')
        self.assertEqual(after_combo['last_event']['player_id'], self.friend.id)
        self.assertAlmostEqual(after_combo['health'], before_combo['health'] + after_combo['last_event']['delta'], delta=.1)

    def test_solo_sprint_restarts_and_immediate_success_keeps_answer_receipt(self):
        room = self.create(mode='sprint', rounds=3, start_now=True, is_public=False)
        page = room.deck[0]
        card = page['cards'][0]
        choice = next(item for item in page['choices'] if item['word_id'] == card['id'])
        first_request = {'game_id': str(room.game_id), 'round_index': 0, 'word_id': card['id'], 'choice_id': choice['id']}
        first = self.call(VocabularyAnswerView, 'post', first_request, room=room).data
        self.assertEqual(first['room']['round_index'], 1)
        self.assertTrue(first['answer']['correct'])
        self.assertEqual(first['answer']['word_id'], card['id'])
        retry = self.call(VocabularyAnswerView, 'post', first_request, room=room).data
        self.assertEqual(first['answer'], retry['answer'])
        self.assertEqual(first['room']['players'][0]['score'], retry['room']['players'][0]['score'])
        self.answer(room)
        finished = self.answer(room).data['room']
        self.assertEqual(finished['state'], 'finished')
        rematch = self.control(room, 'rematch').data['room']
        self.assertEqual(rematch['state'], 'playing')
        self.assertNotEqual(rematch['game_id'], finished['game_id'])
        self.assertEqual(rematch['round_index'], 0)

    def test_solo_orbit_progress_survives_reload_and_rematch_resets_it(self):
        empty = {'correct': 0, 'wrong': 0, 'best_streak': 0}
        modes = self.call(VocabularyCatalogView).data['modes']
        self.assertNotIn('orbit', {mode['id'] for mode in modes})
        self.assertIn({'id': 'treasure', 'name': '迷雾寻宝'}, modes)
        room = self.create(mode='orbit', rounds=4, start_now=True, is_public=False)
        initial = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(initial['orbit'], empty)
        self.assertEqual(len(initial['question']['cards']), 1)
        self.assertEqual(len(initial['question']['choices']), 4)
        self.assertEqual(initial['review'], [])

        first = self.answer(room).data
        self.assertTrue(first['answer']['correct'])
        self.assertEqual(first['room']['round_index'], 1)
        self.answer(room)
        miss = self.answer(room, wrong=True).data
        self.assertFalse(miss['answer']['correct'])
        self.assertTrue(miss['room']['question']['revealing'])
        self.assertIsNotNone(miss['room']['question']['next_at'])
        self.assertIn('correct_choice_id', miss['room']['review'][0])
        self.assertEqual(miss['room']['orbit'], {'correct': 2, 'wrong': 1, 'best_streak': 2})

        VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now() - timedelta(seconds=3))
        reloaded = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(reloaded['round_index'], 3)
        self.assertEqual(reloaded['orbit'], miss['room']['orbit'])
        finished = self.answer(room).data['room']
        self.assertEqual(finished['state'], 'finished')
        self.assertEqual(finished['orbit'], {'correct': 3, 'wrong': 1, 'best_streak': 2})
        self.assertEqual(finished['summary'], {'answered': 4, 'correct': 3})
        self.assertEqual(VocabularyProgress.objects.filter(user=self.owner).count(), 4)
        self.assertEqual(self.control(room, 'rematch').data['room']['orbit'], empty)

    def test_public_orbit_advances_together_and_reports_player_progress_separately(self):
        room = self.create(mode='orbit')
        rooms = self.call(VocabularyRoomListView, user=self.friend).data['rooms']
        self.assertEqual(rooms[0]['mode'], 'orbit')
        self.assertEqual(self.join(room).status_code, 200)
        self.assertEqual(self.control(room, 'ready', self.friend, ready=True).status_code, 200)
        self.assertEqual(self.control(room, 'start').status_code, 200)

        host = self.answer(room).data['room']
        friend = self.call(VocabularyRoomDetailView, room=room, user=self.friend).data['room']
        self.assertEqual(host['round_index'], 0)
        self.assertEqual(friend['round_index'], 0)
        self.assertEqual(host['orbit']['correct'], 1)
        self.assertEqual(friend['orbit']['correct'], 0)
        self.assertEqual(friend['review'], [])

        friend = self.answer(room, user=self.friend).data['room']
        host = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(friend['round_index'], 1)
        self.assertEqual(host['round_index'], 1)
        self.assertEqual(friend['orbit']['correct'], 1)

    def test_treasure_supplies_deep_risk_rescue_and_finish_are_persisted(self):
        room = self.create(mode='treasure', rounds=7, start_now=True, is_public=False)
        initial = self.call(VocabularyRoomDetailView, room=room).data['room']['treasure']
        self.assertEqual((initial['hp'], initial['max_hp'], initial['gems'], initial['goal']), (5, 5, 0, 10))
        self.assertIsNone(initial['last_move'])
        self.assertEqual({path['id'] for path in initial['paths']}, {'supply', 'trail', 'deep'})
        self.assertEqual(self.answer(room, path=['deep']).status_code, 400)
        self.assertFalse(room.answers.exists())

        def attempt(path, correct):
            result = self.answer(room, path=path, wrong=not correct).data
            self.assertEqual(result['answer']['path'], path)
            if not correct:
                self.assertTrue(result['room']['question']['revealing'])
                self.assertIn('correct_choice_id', result['room']['review'][0])
                VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now() - timedelta(seconds=3))
                self.call(VocabularyRoomDetailView, room=room)
            return result['room']['treasure']

        self.assertEqual(attempt('deep', True)['gems'], 3)
        self.assertEqual(attempt('deep', False)['hp'], 3)
        supplied = attempt('supply', True)
        self.assertEqual((supplied['hp'], supplied['gems']), (5, 4))
        attempt('deep', False)
        attempt('deep', False)
        rescued = attempt('deep', False)
        self.assertEqual((rescued['hp'], rescued['gems'], rescued['rescues']), (3, 2, 1))
        self.assertEqual(rescued['last_move'], {'round_index': 5, 'path': 'deep', 'correct': False,
                                               'gems_delta': -2, 'hp_delta': 2, 'rescued': True})
        reloaded = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(reloaded['treasure'], rescued)
        self.assertEqual(reloaded['players'][0]['gems'], 2)
        finished = self.answer(room).data
        self.assertEqual(finished['answer']['path'], 'trail')
        self.assertEqual(finished['room']['state'], 'finished')
        self.assertEqual(finished['room']['treasure']['gems'], 4)
        self.assertEqual(finished['room']['summary'], {'answered': 7, 'correct': 3})
        self.assertEqual(len(finished['room']['review']), 4)
        rematch = self.control(room, 'rematch').data['room']
        self.assertEqual(rematch['treasure'], initial)
        self.assertTrue(rematch['solo_practice'])
        self.assertEqual(rematch['state'], 'playing')
        self.assertNotEqual(rematch['game_id'], finished['room']['game_id'])

    def test_treasure_players_share_rounds_but_keep_independent_paths_and_gems(self):
        room = self.create(mode='treasure', is_public=False)
        self.assertEqual(self.join(room).status_code, 200)
        self.control(room, 'ready', self.friend, ready=True)
        self.assertEqual(self.control(room, 'start').status_code, 200)
        listed = self.call(VocabularyRoomListView, user=self.friend).data['rooms']
        self.assertEqual([(entry['id'], entry['state'], entry['joined'], entry['mine']) for entry in listed],
                         [(room.id, 'playing', True, False)])
        self.assertEqual(self.call(VocabularyRoomListView, user=self.other).data['rooms'], [])
        first = self.answer(room, path='supply').data
        self.assertEqual(first['room']['round_index'], 0)
        retry = self.answer(room, path='deep').data
        self.assertEqual(retry['answer']['path'], 'supply')
        self.assertEqual(retry['room']['treasure']['gems'], 1)
        self.assertEqual(room.answers.count(), 1)
        friend_view = self.join(room).data['room']
        self.assertEqual(friend_view['question'], first['room']['question'])
        self.assertEqual(friend_view['review'], [])
        self.assertEqual(friend_view['treasure']['gems'], 0)
        next_round = self.answer(room, user=self.friend, path='deep').data['room']
        self.assertEqual(next_round['treasure']['gems'], 3)
        self.assertEqual(next_round['round_index'], 1)
        self.assertEqual({player['id']: player['gems'] for player in next_round['players']},
                         {self.owner.id: 1, self.friend.id: 3})
        host_view = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(host_view['round_index'], 1)
        self.assertEqual(host_view['treasure']['gems'], 1)
        self.assertEqual(self.call(VocabularyRoomDetailView, room=room, user=self.other).status_code, 404)

    def test_treasure_skips_and_timeouts_do_not_apply_a_high_risk_path(self):
        room = self.create(mode='treasure', start_now=True, is_public=False)
        skip = self.answer(room, skip=True, path='deep').data
        self.assertEqual(skip['answer']['path'], 'trail')
        self.assertEqual(skip['room']['treasure']['hp'], 4)
        VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now() - timedelta(seconds=3))
        self.call(VocabularyRoomDetailView, room=room)
        VocabularyRoom.objects.filter(pk=room.pk).update(round_started_at=now() - timedelta(seconds=90))
        timed_out = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(timed_out['answers'][0]['path'], 'trail')
        self.assertEqual(timed_out['treasure']['hp'], 3)

    def test_train_advances_with_streaks_earns_signals_and_resets_on_rematch(self):
        modes = self.call(VocabularyCatalogView).data['modes']
        self.assertIn({'id': 'train', 'name': '词义列车'}, modes)
        room = self.create(mode='train', start_now=True, is_public=False)
        game_id = str(room.game_id)
        initial = self.call(VocabularyRoomDetailView, room=room).data['room']['train']
        self.assertEqual((initial['distance'], initial['goal'], initial['signals']), (0, 8, 1))
        self.assertIsNone(initial['eliminated_choice_id'])

        first_signal = self.control(room, 'train_hint', game_id=game_id, round_index=0).data['room']
        eliminated = first_signal['train']['eliminated_choice_id']
        question = room.deck[0]
        self.assertNotEqual(next(choice['word_id'] for choice in question['choices'] if choice['id'] == eliminated),
                            question['cards'][0]['id'])
        self.assertEqual(first_signal['review'], [])
        self.assertEqual(first_signal['train']['signals'], 0)
        retry = self.control(room, 'train_hint', game_id=game_id, round_index=0).data['room']
        self.assertEqual(retry['revision'], first_signal['revision'])
        self.assertEqual(retry['train'], first_signal['train'])
        self.assertEqual(self.answer(room, choice_id=eliminated).status_code, 409)
        self.assertEqual(room.answers.count(), 0)

        other_wrong = next(choice['id'] for choice in question['choices']
                           if choice['word_id'] != question['cards'][0]['id'] and choice['id'] != eliminated)
        miss = self.answer(room, choice_id=other_wrong).data['room']['train']
        self.assertEqual((miss['distance'], miss['wrong'], miss['streak']), (0, 1, 0))
        self.assertEqual(miss['last_move'], {'round_index': 0, 'correct': False, 'distance_delta': 0, 'express': False})
        VocabularyRoom.objects.filter(pk=room.pk).update(reveal_at=now() - timedelta(seconds=3))
        resumed = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertIsNone(resumed['train']['eliminated_choice_id'])
        no_charge = self.control(room, 'train_hint', game_id=game_id, round_index=1)
        self.assertEqual(no_charge.status_code, 409)

        for expected in (2, 4, 7):
            updated = self.answer(room).data['room']['train']
            self.assertEqual(updated['distance'], expected)
        self.assertEqual((updated['streak'], updated['signals']), (3, 1))
        self.assertEqual(updated['last_move'], {'round_index': 3, 'correct': True, 'distance_delta': 3, 'express': True})
        earned = self.control(room, 'train_hint', game_id=game_id, round_index=4)
        self.assertEqual(earned.status_code, 200)
        self.assertEqual(earned.data['room']['train']['signals'], 0)
        finish = self.answer(room).data['room']
        self.assertEqual(finish['state'], 'finished')
        self.assertTrue(finish['train']['cleared'])
        self.assertEqual(finish['train']['distance'], 9)
        self.assertEqual(finish['players'][0]['train_distance'], 9)
        new_game = self.control(room, 'rematch').data['room']
        self.assertEqual(new_game['train'], initial)
        self.assertNotEqual(new_game['game_id'], game_id)
        self.assertEqual(self.control(room, 'train_hint', game_id=game_id, round_index=0).status_code, 409)

    def test_train_signals_are_private_and_multiplayer_distance_is_synchronized(self):
        room = self.create(mode='train', is_public=False)
        self.assertEqual(self.join(room).status_code, 200)
        self.assertEqual(self.control(room, 'ready', self.friend, ready=True).status_code, 200)
        started = self.control(room, 'start').data['room']
        payload = {'game_id': started['game_id'], 'round_index': 0}
        self.assertEqual(self.control(room, 'train_hint', self.other, **payload).status_code, 404)
        host_hint = self.control(room, 'train_hint', **payload).data['room']
        friend_view = self.join(room).data['room']
        self.assertEqual(host_hint['question'], friend_view['question'])
        self.assertIsNotNone(host_hint['train']['eliminated_choice_id'])
        self.assertIsNone(friend_view['train']['eliminated_choice_id'])
        self.assertEqual(friend_view['train']['signals'], 1)
        first = self.answer(room).data['room']
        self.assertEqual(first['round_index'], 0)
        self.assertEqual({p['id']: p['train_distance'] for p in first['players']}, {self.owner.id: 2, self.friend.id: 0})
        second = self.answer(room, user=self.friend).data['room']
        self.assertEqual(second['round_index'], 1)
        self.assertEqual({p['id']: p['train_distance'] for p in second['players']}, {self.owner.id: 2, self.friend.id: 2})
        self.assertEqual(self.control(room, 'train_hint', **payload).status_code, 409)
        host = self.call(VocabularyRoomDetailView, room=room).data['room']
        self.assertEqual(host['train']['signals'], 0)
        self.assertIsNone(host['train']['eliminated_choice_id'])
        self.assertTrue(self.call(VocabularyRoomDetailView, room=room,
                                 data={'revision': host['revision']}).data['room']['unchanged'])

    def test_kicking_waiting_player_prevents_reads(self):
        room = self.create(); self.join(room)
        self.assertEqual(self.control(room, 'kick', user_id=self.friend.id).status_code, 200)
        self.assertEqual(self.call(VocabularyRoomDetailView, room=room, user=self.friend).status_code, 404)
