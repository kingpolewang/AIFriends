"""Server-side combat for the vocabulary room's two-fighter arena."""

WIDTH, HEIGHT = 11, 7
MONSTER_ID = 0
XP_LEVELS = (0, 3, 7, 12, 18)
DIRECTIONS = {'left': (-1, 0), 'right': (1, 0), 'up': (0, -1), 'down': (0, 1),
              'up-left': (-1, -1), 'up-right': (1, -1), 'down-left': (-1, 1), 'down-right': (1, 1)}
SKILLS = {
    'strike': {'label': '斩击', 'level': 1, 'energy': 1, 'cooldown': 900, 'range': 2},
    'dash': {'label': '闪避', 'level': 1, 'energy': 0, 'cooldown': 1600},
    'pulse': {'label': '词能波', 'level': 3, 'energy': 2, 'cooldown': 2100, 'range': 4},
    'guard': {'label': '护盾', 'level': 2, 'energy': 2, 'cooldown': 6000},
    'heal': {'label': '回声疗愈', 'level': 2, 'energy': 3, 'cooldown': 8500},
    'nova': {'label': '星爆冲击', 'level': 4, 'energy': 4, 'cooldown': 6500, 'range': 5},
}


def stamp(at):
    return int(at.timestamp() * 1000)


def fighter(user_id, x):
    return {'id': user_id, 'x': x, 'y': HEIGHT // 2, 'hp': 150, 'max_hp': 150, 'xp': 0,
            'level': 1, 'energy': 0, 'guard_until': 0, 'evade_until': 0, 'ready_at': {}, 'seq': 0,
            'facing': 'right' if x < WIDTH // 2 else 'left'}


def new_arena(user_ids, at, practice=False):
    first, second = [user_ids[0], MONSTER_ID] if practice else user_ids
    fighters = [fighter(first, 1), fighter(second, WIDTH - 2)]
    return {'fighters': fighters, 'practice': practice,
            'bot_at': stamp(at) + 5000, 'final_at': None, 'first': None, 'result': None,
            'events': [], 'event_id': 0}


def event(arena, kind, actor, **data):
    arena['event_id'] += 1
    arena['events'] = [*arena['events'][-5:], {'id': arena['event_id'], 'kind': kind, 'actor': actor, **data}]


def opponents(arena, user_id):
    first, second = arena['fighters']
    return (first, second) if first['id'] == user_id else (second, first)


def reward(arena, user_id, round_index, *, score=0):
    player, _ = opponents(arena, user_id)
    first = not arena['practice'] and (not arena['first'] or arena['first']['round'] != round_index)
    if first:
        arena['first'] = {'round': round_index, 'id': user_id}
    earned_xp = 2 if first else 1
    earned_energy = 2 if first else 1
    player['xp'] += earned_xp
    player['energy'] += earned_energy
    level = sum(player['xp'] >= threshold for threshold in XP_LEVELS)
    if level > player['level']:
        gained = level - player['level']
        player['level'] = level
        player['hp'] = min(player['max_hp'], player['hp'] + 10 * gained)
        event(arena, 'level', user_id, value=level, first=first, score=score, xp=earned_xp, energy=earned_energy)
    else:
        event(arena, 'answer', user_id, value=earned_xp, first=first, score=score, energy=earned_energy)


def distance(player, enemy):
    return max(abs(player['x'] - enemy['x']), abs(player['y'] - enemy['y']))


def move(player, enemy, direction, steps):
    dx, dy = DIRECTIONS[direction]
    moved = False
    for _ in range(steps):
        x, y = player['x'] + dx, player['y'] + dy
        if not (0 <= x < WIDTH and 0 <= y < HEIGHT) or (x, y) == (enemy['x'], enemy['y']):
            break
        player.update(x=x, y=y, facing=direction)
        moved = True
    return moved


def hit(arena, player, enemy, action, amount, ms):
    if enemy.get('evade_until', 0) > ms:
        event(arena, 'dodge', enemy['id'])
        return
    if enemy['guard_until'] > ms:
        amount = max(1, amount // 3)
    amount = min(amount, enemy['hp'])
    enemy['hp'] -= amount
    event(arena, action, player['id'], target=enemy['id'], value=amount)


def command(arena, user_id, sequence, action, direction, at):
    """Apply one validated command. Return (changed, notice) for the requesting player."""
    player, enemy = opponents(arena, user_id)
    if sequence <= player['seq']:
        return False, ''
    ms = stamp(at)
    if player['ready_at'].get(action, 0) > ms:
        return False, '技能冷却中' if action != 'move' else ''
    if action == 'move':
        if not move(player, enemy, direction, 1):
            return False, ''
        player['ready_at']['move'] = ms + 125
        player['seq'] = sequence
        return True, ''

    technique = action
    skill = SKILLS[technique]
    if player['level'] < skill['level']:
        return False, f"达到 Lv.{skill['level']} 解锁{skill['label']}"
    if player['energy'] < skill['energy']:
        return False, '词能不足，答对题目可补充'
    if 'range' in skill and distance(player, enemy) > skill['range']:
        return False, '对手不在技能范围内'
    if action == 'dash':
        if not move(player, enemy, direction, 2):
            return False, '此方向无法闪步'
        player['evade_until'] = ms + 750
        event(arena, 'dash', user_id)
    elif action == 'guard':
        player['guard_until'] = ms + 2000
        event(arena, 'guard', user_id)
    elif action == 'heal':
        restored = min(20, player['max_hp'] - player['hp'])
        player['hp'] += restored
        event(arena, 'heal', user_id, target=user_id, value=restored)
    elif action == 'nova':
        amount = 42 + 3 * (player['level'] - SKILLS['nova']['level'])
        hit(arena, player, enemy, 'nova', amount, ms)
    else:
        amount = (17 if technique == 'strike' else 27) + 2 * (player['level'] - SKILLS[technique]['level'])
        hit(arena, player, enemy, technique, amount, ms)
    player['energy'] -= skill['energy']
    if action in ('strike', 'pulse'):
        player['ready_at']['strike'] = player['ready_at']['pulse'] = ms + skill['cooldown']
    else:
        player['ready_at'][action] = ms + skill['cooldown']
    player['seq'] = sequence
    return True, ''


def step_monster(arena, at):
    ms = stamp(at)
    if not arena['practice'] or arena['bot_at'] > ms:
        return False
    bot, player = opponents(arena, MONSTER_ID)
    if distance(bot, player) == 1:
        hit(arena, bot, player, 'strike', 8, ms)
        arena['bot_at'] = ms + 2600
    else:
        dx, dy = player['x'] - bot['x'], player['y'] - bot['y']
        direction = ('right' if dx > 0 else 'left') if abs(dx) >= abs(dy) else ('down' if dy > 0 else 'up')
        move(bot, player, direction, 1)
        arena['bot_at'] = ms + 1400
    return True


def result(arena):
    first, second = arena['fighters']
    if not first['hp'] or not second['hp']:
        return {'winner_id': (first if first['hp'] else second)['id'], 'reason': 'ko'}
    return None


def forfeit(arena, user_id):
    player, enemy = opponents(arena, user_id)
    player['hp'] = 0
    arena['result'] = {'winner_id': enemy['id'], 'reason': 'forfeit'}


def public_state(arena, user_id, round_index):
    player, _ = opponents(arena, user_id)
    active_attack = SKILLS['strike']
    return {
        'width': WIDTH, 'height': HEIGHT, 'practice': arena['practice'], 'max_energy': None,
        'fighters': [{key: value for key, value in player.items() if player['id'] == user_id or key not in ('seq', 'ready_at')}
                     for player in arena['fighters']],
        'skills': {name: {**skill} for name, skill in SKILLS.items()},
        'attack': {'label': active_attack['label'], 'energy': active_attack['energy'], 'range': active_attack['range']},
        'next_xp': next((threshold for threshold in XP_LEVELS if threshold > player['xp']), None),
        'first_id': arena['first']['id'] if arena['first'] and arena['first']['round'] == round_index else None,
        'final_at': arena.get('final_at'), 'result': arena.get('result'), 'events': arena.get('events', []),
    }
