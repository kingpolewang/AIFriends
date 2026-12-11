import math
import secrets
import uuid
from collections import Counter, defaultdict
from datetime import timedelta
from random import Random
from django.utils.timezone import now
from django.db.models import Count, Q
from rest_framework.exceptions import ValidationError
from web.models.vocabulary import VocabularyWord, VocabularyProgress, VocabularyRoom, VocabularyMember, VocabularyAnswer
from web.services.vocabulary_puzzles import PUZZLES
from web.services import vocabulary_battle as battle, vocabulary_train as train

MODES = dict(VocabularyRoom.MODES)
MAX_PLAYERS = 8
REVEAL_SECONDS = 2
BATTLE_REVEAL_SECONDS = 0.12
BATTLE_WRONG_REVEAL_SECONDS = 2
BOSS_MAX_HP = 100
BOSS_TEAM_BONUS_PERCENT = 35
TREASURE_MAX_HP = 5
TREASURE_RESCUE_HP = 3
TREASURE_RESCUE_COST = 2
TREASURE_DEFAULT_PATH = 'trail'
TREASURE_PATHS = {
    'supply': {'reward': 1, 'heal': 2, 'damage': 1},
    'trail': {'reward': 2, 'heal': 0, 'damage': 1},
    'deep': {'reward': 3, 'heal': 0, 'damage': 2},
}


def room_capacity(mode):
    return 2 if mode == 'battle' else MAX_PLAYERS


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValidationError({'result': f'参数需要是 {low} 至 {high} 的整数'})
    return value


def word_data(word):
    return {'id': word.id, 'term': word.term, 'translation': word.translation,
            'category': word.category, 'part_of_speech': word.part_of_speech,
            'hint': word.hint, 'example': word.example, 'example_translation': word.example_translation}


def question_rng(room, at, purpose):
    """Create a fresh per-game/per-question shuffle using wall-clock time and OS entropy."""
    timestamp = int(at.timestamp() * 1_000_000)
    seed = f'{room.pk}:{room.game_id}:{room.round_index}:{timestamp}:{purpose}:{secrets.token_hex(16)}'
    return Random(seed)


def question_page(selected, pool, rng=None):
    rng = rng or secrets.SystemRandom()
    choices = selected[:]
    if len(selected) == 1:
        used = {selected[0].translation}
        candidates = list(pool)
        rng.shuffle(candidates)
        for word in candidates:
            if word.translation not in used:
                choices.append(word)
                used.add(word.translation)
            if len(choices) == 4:
                break
    rng.shuffle(choices)
    return {'cards': [word_data(word) for word in selected],
            'choices': [{'id': index, 'word_id': word.id, 'text': word.translation} for index, word in enumerate(choices)]}


def current_question(room):
    index = 0 if room.mode == 'battle' and room.arena.get('endless') else room.round_index
    return room.deck[index] if 0 <= index < len(room.deck) else None


def new_battle_question(room, at):
    """Replace the active question while keeping the distinct words of this pass in the answer history."""
    active = VocabularyWord.objects.filter(active=True)
    words = list(active.filter(category=room.category)) if room.category else list(active)
    pool = words if len({word.translation for word in words}) >= 4 else list(active)
    targets = words or pool
    rng = question_rng(room, at, 'endless-arena')
    previous = room.deck[-1] if room.deck else None
    if len({word.translation for word in pool}) < 4:
        # An administrator can disable words during play. An existing question remains usable.
        if previous:
            return previous
        raise ValidationError({'result': '词库至少需要四种不同释义才能开局'})
    cycle_start = room.arena.get('cycle_start', 0)
    seen = set(room.answers.filter(game_id=room.game_id, round_index__gte=cycle_start)
               .values_list('word_id', flat=True).distinct())
    available = [word for word in targets if word.id not in seen]
    if not available:
        room.arena['cycle_start'] = room.round_index
        available = targets[:]
    last_id = previous['cards'][0]['id'] if previous else None
    if last_id is not None and len(available) > 1:
        without_previous = [word for word in available if word.id != last_id]
        if without_previous:
            available = without_previous
    # The arena draws uniformly from unseen words so each run feels different.
    return question_page([rng.choice(available)], pool, rng)


def begin_battle_question(room, at):
    room.deck = [new_battle_question(room, at)]
    room.arena['endless'] = True
    room.arena.pop('final_at', None)
    room.round_started_at = at
    room.reveal_at = None


def advance_battle_question(room, at):
    room.round_index += 1
    room.reveal_at = None
    room.round_started_at = at
    begin_battle_question(room, at)
    room.revision += 1
    room.updated_at = at
    room.save()


def round_all_correct(room):
    active_ids = set(room.members.filter(active=True).values_list('user_id', flat=True))
    page = current_question(room)
    if not active_ids or not page:
        return False
    expected = {(user_id, card['id']) for user_id in active_ids for card in page['cards']}
    answers = room.answers.filter(game_id=room.game_id, round_index=room.round_index)
    correct = set(answers.filter(correct=True).values_list('user_id', 'word_id'))
    return expected.issubset(correct)


def battle_reveal_seconds(room):
    answers = room.answers.filter(game_id=room.game_id, round_index=room.round_index)
    if answers.filter(correct=False).exists():
        return BATTLE_WRONG_REVEAL_SECONDS if room.mode == 'battle' else REVEAL_SECONDS
    return BATTLE_REVEAL_SECONDS if room.mode == 'battle' else 0


def advance_question(room, at):
    if room.mode == 'battle':
        advance_battle_question(room, at)
        return
    room.round_index += 1
    room.reveal_at = None
    room.round_started_at = at
    if room.round_index >= len(room.deck):
        room.state = 'finished'
    room.revision += 1
    room.updated_at = at
    room.save()


def team_progress(room, active_ids=None):
    words = sum(len(page['cards']) for page in room.deck)
    target = max(1, math.ceil(words * room.player_count * .7))
    member_target = max(1, math.ceil(words * .5))
    team_size = room.player_count
    damage_per_hit = BOSS_MAX_HP / target
    heal_per_miss = max(math.ceil(damage_per_hit + 1), math.ceil(damage_per_hit * 1.5))
    # Multiplying HP by the hit target lets the ordinary attack be an exact
    # integer, so the last required hit always clears the health bar.
    max_health = BOSS_MAX_HP * target
    health = max_health
    combo_damage = BOSS_MAX_HP * team_size * BOSS_TEAM_BONUS_PERCENT // 100 if team_size > 1 else 0
    counts = Counter()
    round_hits = Counter()
    misses = combos = 0
    last_event = None
    answers = room.answers.filter(game_id=room.game_id).order_by('created_at', 'id').values_list(
        'id', 'user_id', 'round_index', 'correct')
    for answer_id, user_id, round_index, correct in answers:
        before = health
        if correct:
            counts[user_id] += 1
            round_hits[round_index] += 1
            full_team_hit = combo_damage and round_hits[round_index] == team_size
            kind = 'combo' if full_team_hit else 'hit'
            if full_team_hit:
                combos += 1
            health = max(0, health - BOSS_MAX_HP - (combo_damage if full_team_hit else 0))
        else:
            kind = 'heal'
            misses += 1
            health = min(max_health, health + heal_per_miss * target)
        last_event = {'id': answer_id, 'kind': kind, 'delta': round((health - before) / target, 1),
                      'round_index': round_index, 'player_id': user_id}
    active_ids = active_ids if active_ids is not None else list(room.members.filter(active=True).values_list('user_id', flat=True))
    hits = sum(counts.values())
    won = health == 0 and bool(active_ids) and all(counts.get(user_id, 0) >= member_target for user_id in active_ids)
    return {'hits': hits, 'misses': misses, 'target': target, 'remaining': math.ceil(health / BOSS_MAX_HP),
            'health': max(.1, round(health / target, 1)) if health else 0, 'max_hp': BOSS_MAX_HP,
            'damage_per_hit': round(damage_per_hit, 1), 'heal_per_miss': heal_per_miss,
            'won': won, 'member_target': member_target, 'member_hits': dict(counts),
            'combos': combos, 'combo_bonus': round(combo_damage / target, 1), 'last_event': last_event}


def available_words(room):
    pool = VocabularyWord.objects.filter(active=True)
    if room.category:
        pool = pool.filter(category=room.category)
    if room.mode == 'puzzle':
        words = list(pool.filter(term__in=PUZZLES.keys()))
        if not words:
            raise ValidationError({'result': '此分类没有释义拼图题，请选择其他分类或全部词汇'})
        return words
    words = list(pool)
    if room.mode == 'pairs':
        words = [word for word in words if len(word.term) <= 75]
    if len({word.translation for word in words}) < 4:
        raise ValidationError({'result': '此分类至少需要4个不同释义的启用词项；配对模式需英文长度不超过75字符，请切换分类或玩法'})
    return words


def make_deck(room, user, at=None):
    words = available_words(room)
    at = at or now()
    rng = question_rng(room, at, 'round-deck')
    # Keep review words more likely while mixing them through fresh words to avoid the same opening every run.
    weak = set(VocabularyProgress.objects.filter(user=user, word__in=words).filter(
        Q(box=0, mistakes__gt=0) | Q(attempts__gt=0, due_at__lte=now())).values_list('word_id', flat=True))
    review_words = [word for word in words if word.id in weak]
    fresh_words = [word for word in words if word.id not in weak]
    rng.shuffle(review_words)
    rng.shuffle(fresh_words)
    words = []
    while review_words or fresh_words:
        choose_review = review_words and (not fresh_words or rng.random() < .62)
        words.append((review_words if choose_review else fresh_words).pop())
    if room.mode == 'puzzle':
        deck = []
        for word in words[:room.rounds]:
            parts, distractor = PUZZLES[word.term]
            fragments = [{'text': text, 'position': index} for index, text in enumerate((*parts, distractor))]
            rng.shuffle(fragments)
            for key, fragment in enumerate(fragments):
                fragment['id'] = key
            solution = sorted(fragments, key=lambda fragment: fragment['position'])[:len(parts)]
            deck.append({
                'cards': [word_data(word)], 'choices': [],
                'puzzle': {'pieces': [{'id': item['id'], 'text': item['text']} for item in fragments],
                           'solution': [item['id'] for item in solution]},
            })
        return deck
    count = 4 if room.mode == 'pairs' else 1
    deck, cursor, previous_id = [], 0, None

    def draw_word():
        nonlocal cursor
        if cursor >= len(words):
            rng.shuffle(words)
            cursor = 0
            if previous_id is not None and len(words) > 1 and words[0].id == previous_id:
                alternate = next((index for index, word in enumerate(words[1:], 1) if word.id != previous_id), None)
                if alternate is not None:
                    words[0], words[alternate] = words[alternate], words[0]
        word = words[cursor]
        cursor += 1
        return word

    for _ in range(room.rounds):
        selected = []
        for _attempt in range(len(words) * 2):
            word = draw_word()
            if all(other.translation != word.translation for other in selected):
                selected.append(word)
            if len(selected) == count:
                break
        if len(selected) != count:
            raise ValidationError({'result': '题库释义不足以生成本轮不重复题目，请切换玩法或分类'})
        previous_id = selected[-1].id
        deck.append(question_page(selected, words, rng))
    return deck


def remember(user_id, word_id, correct):
    progress, _ = VocabularyProgress.objects.select_for_update().get_or_create(user_id=user_id, word_id=word_id)
    progress.attempts += 1
    progress.correct += int(correct)
    progress.mistakes += int(not correct)
    progress.box = min(5, progress.box + 1) if correct else 0
    days = [0, 1, 3, 7, 14, 30][progress.box]
    progress.due_at = now() + (timedelta(days=days) if correct else timedelta(minutes=5))
    progress.updated_at = now()
    progress.save()


def save_answer(room, member, card, choice_id, at, *, piece_ids=None, adventure_path=None):
    page = current_question(room)
    if piece_ids is not None:
        correct = piece_ids == page['puzzle']['solution']
    else:
        choice = next((choice for choice in page['choices'] if choice['id'] == choice_id), None)
        correct = bool(choice and choice['word_id'] == card['id'])
    elapsed = max(0, (at - room.round_started_at).total_seconds())
    combo = min(99, member.combo + 1) if correct else 0
    speed_bonus = int(30 * max(0, 1 - elapsed / room.seconds))
    combo_bonus = min(combo, 10) * 5
    points = 100 + speed_bonus + combo_bonus if correct else 0
    path = (adventure_path or TREASURE_DEFAULT_PATH) if room.mode == 'treasure' else None
    answer, created = VocabularyAnswer.objects.get_or_create(room=room, game_id=room.game_id,
        user_id=member.user_id, round_index=room.round_index, word_id=card['id'],
        defaults={'choice_id': choice_id, 'correct': correct, 'points': points,
                  'adventure_path': path, 'created_at': at})
    if created:
        member.score += points; member.combo = combo
        member.save(update_fields=['score', 'combo'])
        remember(member.user_id, card['id'], correct)
        if correct and room.mode == 'battle':
            battle.reward(room.arena, member.user_id, room.round_index, score=points)
        room.revision += 1
    return answer


def answer_data(answer):
    data = {'word_id': answer.word_id, 'choice_id': answer.choice_id, 'correct': answer.correct,
            'points': answer.points}
    if answer.adventure_path:
        data['path'] = answer.adventure_path
    return data


def initial_treasure_progress():
    return {'hp': TREASURE_MAX_HP, 'gems': 0, 'correct': 0, 'wrong': 0, 'rescues': 0, 'last_move': None}


def treasure_progress(room, user_ids):
    # Replaying at most one move per player per round keeps repair, retries, and reconnects consistent.
    progress = defaultdict(initial_treasure_progress)
    if not room.deck:
        return progress
    moves = room.answers.filter(game_id=room.game_id, user_id__in=user_ids).order_by('round_index', 'id')
    for user_id, round_index, path, correct in moves.values_list('user_id', 'round_index', 'adventure_path', 'correct'):
        state = progress[user_id]
        path = path or TREASURE_DEFAULT_PATH
        rules = TREASURE_PATHS[path]
        previous_hp, previous_gems = state['hp'], state['gems']
        rescued = False
        if correct:
            state['correct'] += 1
            state['hp'] = min(TREASURE_MAX_HP, previous_hp + rules['heal'])
            state['gems'] += rules['reward']
        else:
            state['wrong'] += 1
            state['hp'] -= rules['damage']
            if state['hp'] <= 0:
                rescued = True
                state['rescues'] += 1
                state['hp'] = TREASURE_RESCUE_HP
                state['gems'] = max(0, previous_gems - TREASURE_RESCUE_COST)
        state['last_move'] = {'round_index': round_index, 'path': path, 'correct': correct,
                              'gems_delta': state['gems'] - previous_gems, 'hp_delta': state['hp'] - previous_hp,
                              'rescued': rescued}
    return progress


def update_battle(room, at, *, changed=False):
    arena = room.arena
    outcome = arena['result'] or battle.result(arena)
    if not outcome and battle.step_monster(arena, at):
        changed = True
        outcome = battle.result(arena)
    if outcome:
        arena['result'] = outcome
        room.state = 'finished'
        changed = True
    if changed:
        room.revision += 1
        room.updated_at = at
        room.save(update_fields=['arena', 'state', 'revision', 'updated_at'])


def finish_boss_if_won(room, at):
    if room.mode != 'boss' or not room.deck or not team_progress(room)['won']:
        return False
    room.state = 'finished'; room.reveal_at = None
    room.revision += 1; room.updated_at = at
    room.save(update_fields=['state', 'reveal_at', 'revision', 'updated_at'])
    return True


def tick(room, at=None):
    at = at or now()
    if room.state != 'playing':
        return
    if room.mode == 'battle':
        update_battle(room, at)
        if room.state == 'finished':
            return
        if current_question(room) is None:
            begin_battle_question(room, at)
            room.revision += 1; room.updated_at = at; room.save()
            return
    if room.reveal_at:
        reveal_duration = battle_reveal_seconds(room)
        if at < room.reveal_at + timedelta(seconds=reveal_duration):
            return
        advance_question(room, at)
        return
    cards = current_question(room)['cards']
    members = list(room.members.filter(active=True))
    answered = set(room.answers.filter(game_id=room.game_id, round_index=room.round_index).values_list('user_id', 'word_id'))
    complete = bool(members) and all((member.user_id, card['id']) in answered for member in members for card in cards)
    if not complete and at < room.round_started_at + timedelta(seconds=room.seconds):
        return
    for member in members:
        for card in cards:
            if (member.user_id, card['id']) not in answered:
                save_answer(room, member, card, None, at)
    room.reveal_at = at
    room.revision += 1; room.updated_at = at; room.save()


def start(room, user, *, solo=False):
    if room.state != 'waiting':
        raise ValidationError({'result': '当前游戏不能重复开始'})
    members = room.members.filter(active=True)
    user_ids = None
    if room.mode == 'battle':
        user_ids = list(members.order_by('id').values_list('user_id', flat=True))
        if len(user_ids) != (1 if solo else 2):
            raise ValidationError({'result': '双人擂台需要两名玩家，单人可在大厅选择训练'})
    if room.mode != 'battle' and members.exclude(user=user).filter(ready=False).exists():
        raise ValidationError({'result': '请等待其他玩家准备，或移出已离线玩家'})
    if user_ids:
        available_words(room)
    room.game_id = uuid.uuid4(); room.round_index = 0; room.reveal_at = None; room.deck = []
    if not user_ids:
        room.deck = make_deck(room, user, now())
    room.player_count = members.count()
    # A rematch replaces temporary answer rows; durable learning progress is retained.
    room.answers.all().delete()
    room.round_started_at = now(); room.state = 'playing'
    room.arena = battle.new_arena(user_ids, room.round_started_at, practice=solo) if user_ids else {'practice': True} if solo else {}
    if user_ids:
        begin_battle_question(room, room.round_started_at)
    members.update(score=0, combo=0)
    room.revision += 1; room.updated_at = now(); room.save()


def room_data(room, user, since=None):
    at = now()
    players = list(room.members.filter(active=True).select_related('user').order_by('-score', 'id'))
    data = {'server_time': at.isoformat(), 'revision': room.revision,
            'players': [{'id': member.user_id, 'name': member.user.username, 'score': member.score,
                         'combo': member.combo, 'ready': member.ready,
                         'online': member.last_seen_at >= at - timedelta(seconds=45)} for member in players]}
    if str(since) == str(room.revision):
        return {**data, 'unchanged': True}
    data.update({'id': room.id, 'code': room.code, 'name': room.name, 'owner_id': room.owner_id,
        'mode': room.mode, 'category': room.category, 'rounds': None if room.mode == 'battle' else len(room.deck) or room.rounds, 'seconds': room.seconds,
        'capacity': room_capacity(room.mode),
        'is_public': room.is_public, 'solo_practice': bool(room.arena.get('practice')), 'state': room.state, 'game_id': str(room.game_id),
        'round_index': room.round_index, 'question': None, 'answers': [], 'review': [], 'team': None})
    if room.mode == 'sprint':
        progress = room.answers.filter(game_id=room.game_id, user=user).aggregate(
            correct_count=Count('id', filter=Q(correct=True)), wrong_count=Count('id', filter=Q(correct=False)))
        data['sprint'] = {'correct': progress['correct_count'], 'wrong': progress['wrong_count']}
    if room.mode == 'orbit':
        results = room.answers.filter(game_id=room.game_id, user=user).order_by('round_index').values_list('correct', flat=True)
        correct = wrong = streak = best_streak = 0
        for hit in results:
            if hit:
                correct += 1
                streak += 1
                best_streak = max(best_streak, streak)
            else:
                wrong += 1
                streak = 0
        data['orbit'] = {'correct': correct, 'wrong': wrong, 'best_streak': best_streak}
    if room.mode == 'treasure':
        progress = treasure_progress(room, [player['id'] for player in data['players']])
        state = progress[user.id]
        goal = math.ceil(room.rounds * 1.3)
        data['treasure'] = {**state, 'max_hp': TREASURE_MAX_HP, 'goal': goal,
                            'cleared': state['gems'] >= goal,
                            'rescue_hp': TREASURE_RESCUE_HP, 'rescue_cost': TREASURE_RESCUE_COST,
                            'paths': [{'id': path, **rules} for path, rules in TREASURE_PATHS.items()]}
        for player in data['players']:
            player['gems'] = progress[player['id']]['gems']
    if room.mode == 'train':
        progress = train.progress_by_player(room, [player['id'] for player in data['players']])
        data['train'] = train.public_progress(room, user.id, progress[user.id])
        for player in data['players']:
            player['train_distance'] = progress[player['id']]['distance']
    if room.mode == 'battle' and room.arena:
        data['arena'] = battle.public_state(room.arena, user.id, room.round_index)
    page = current_question(room) if room.state == 'playing' else None
    if page:
        reveal_duration = battle_reveal_seconds(room)
        data['question'] = {'cards': [{'id': card['id'], 'term': card['term'], 'part_of_speech': card['part_of_speech']} for card in page['cards']],
            'choices': [{'id': choice['id'], 'text': choice['text']} for choice in page['choices']], 'deadline': (room.round_started_at + timedelta(seconds=room.seconds)).isoformat(),
            'revealing': bool(room.reveal_at),
            'next_at': (room.reveal_at + timedelta(seconds=reveal_duration)).isoformat() if room.reveal_at else None}
        if puzzle := page.get('puzzle'):
            data['question']['puzzle'] = {'pieces': puzzle['pieces'], 'size': len(puzzle['solution'])}
        own = room.answers.filter(game_id=room.game_id, round_index=room.round_index, user=user)
        data['answers'] = [answer_data(answer) for answer in own]
        shown = {answer['word_id'] for answer in data['answers']}
        data['review'] = [card for card in page['cards'] if room.reveal_at or card['id'] in shown]
        if puzzle and data['review']:
            pieces = {piece['id']: piece['text'] for piece in puzzle['pieces']}
            data['review'] = [{**card, 'puzzle_translation': ''.join(pieces[index] for index in puzzle['solution'])} for card in data['review']]
        elif data['review']:
            answer_choices = {choice['word_id']: choice['id'] for choice in page['choices']}
            data['review'] = [{**card, 'correct_choice_id': answer_choices.get(card['id'])} for card in data['review']]
    elif room.state == 'finished':
        answers = room.answers.filter(game_id=room.game_id, user=user)
        data['summary'] = {'answered': answers.count(), 'correct': answers.filter(correct=True).count()}
        missed = answers.filter(correct=False).values_list('word_id', flat=True)
        data['review'] = [word_data(word) for word in VocabularyWord.objects.filter(pk__in=missed)[:30]]
    if room.mode == 'boss' and room.deck:
        data['team'] = team_progress(room, [member.user_id for member in players])
    return data
