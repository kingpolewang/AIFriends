from django.db import migrations, models


def normalize_font_family(apps, schema_editor):
    UserProfile = apps.get_model('web', 'UserProfile')
    mapping = {
        '思源黑体': 'Noto Sans SC',
        'HarmonyOS Sans SC': 'Noto Sans SC',
        '微软雅黑': 'Noto Sans SC',
        '宋体': 'Noto Serif SC',
        '黑体': 'Noto Sans SC',
        '楷体': 'LXGW WenKai',
        '仿宋': 'Noto Serif SC',
        '等线': 'Noto Sans SC',
        '阿里巴巴普惠体': 'Noto Sans SC',
        '霞鹜文楷': 'LXGW WenKai',
        '站酷快乐体': 'ZCOOL KuaiLe',
        '优设标题黑': 'ZCOOL XiaoWei',
        '庞门正道标题体': 'ZCOOL XiaoWei',
        'Inter': 'Noto Sans SC',
        'Roboto': 'Noto Sans SC',
        'Open Sans': 'Noto Sans SC',
        'Noto Sans': 'Noto Sans SC',
    }
    for profile in UserProfile.objects.all().only('id', 'font_family'):
        new_font = mapping.get(profile.font_family)
        if new_font:
            UserProfile.objects.filter(pk=profile.pk).update(font_family=new_font)


class Migration(migrations.Migration):
    dependencies = [
        ('web', '0014_userprofile_background_opacity_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userprofile',
            name='font_family',
            field=models.CharField(default='Noto Sans SC', max_length=40),
        ),
        migrations.RunPython(normalize_font_family, migrations.RunPython.noop),
    ]
