import json
from pathlib import Path
from django.db import migrations


def seed_words(apps, schema_editor):
    Word = apps.get_model('web', 'VocabularyWord')
    alias = schema_editor.connection.alias
    path = Path(__file__).resolve().parents[1] / 'data' / 'cet6_seed_v2.json'
    payload = json.loads(path.read_text(encoding='utf-8'))
    canonical = lambda term: ' '.join(term.strip().split()).casefold()
    existing = {canonical(term) for term in Word.objects.using(alias).values_list('term', flat=True)}
    additions = []
    for row in payload['words']:
        term = ' '.join(row['term'].strip().split())
        if canonical(term) in existing:
            continue
        existing.add(canonical(term))
        additions.append(Word(term=term, translation=row['translation'], category=row['category'],
            part_of_speech=row['part_of_speech'], hint=row['hint']))
    # Keep IDs, edited meanings, disabled flags and all learning records untouched.
    Word.objects.using(alias).bulk_create(additions, batch_size=200)


class Migration(migrations.Migration):
    dependencies = [('web', '0029_seed_vocabulary_v1')]
    operations = [migrations.RunPython(seed_words, migrations.RunPython.noop)]
