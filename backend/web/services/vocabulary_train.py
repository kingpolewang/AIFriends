from collections import defaultdict


def initial_progress():
    return {'distance': 0, 'correct': 0, 'wrong': 0, 'streak': 0, 'last_move': None}


def progress_by_player(room, user_ids):
    progress = defaultdict(initial_progress)
    if not room.deck:
        return progress

    answers = room.answers.filter(game_id=room.game_id, user_id__in=user_ids).order_by('round_index', 'id')
    for user_id, round_index, correct in answers.values_list('user_id', 'round_index', 'correct'):
        state = progress[user_id]
        state['correct'] += int(correct)
        state['wrong'] += int(not correct)
        state['streak'] = state['streak'] + 1 if correct else 0
        express = correct and state['streak'] % 3 == 0
        distance = 2 + int(express) if correct else 0
        state['distance'] += distance
        state['last_move'] = {
            'round_index': round_index, 'correct': correct, 'distance_delta': distance, 'express': express,
        }
    return progress


def signal_history(room, user_id):
    return room.arena.get('train_signals', {}).get(str(user_id), {})


def available_signals(correct, history):
    return max(0, 1 + correct // 3 - len(history))


def public_progress(room, user_id, state):
    goal = (8 * room.rounds + 4) // 5
    history = signal_history(room, user_id)
    return {
        **state,
        'goal': goal,
        'cleared': state['distance'] >= goal,
        'signals': available_signals(state['correct'], history),
        'eliminated_choice_id': history.get(str(room.round_index)) if room.state == 'playing' else None,
    }
