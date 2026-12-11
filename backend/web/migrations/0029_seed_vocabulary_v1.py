from pathlib import Path
from django.db import migrations


def seed_words(apps, schema_editor):
    Word = apps.get_model('web', 'VocabularyWord')
    path = Path(__file__).resolve().parents[1] / 'data' / 'cet6_seed_v1.txt'
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        category, pos, term, translation, hint = line.split('|', 4)
        # Initial seed never replaces an administrator's edited or existing entries.
        Word.objects.using(schema_editor.connection.alias).get_or_create(term=term,
            defaults={'category': category, 'part_of_speech': pos, 'translation': translation, 'hint': hint})


class Migration(migrations.Migration):
    dependencies = [('web', '0028_vocabularyword_vocabularyroom_vocabularymember_and_more')]
    operations = [migrations.RunPython(seed_words, migrations.RunPython.noop)]
