from django.db import migrations


def seed_categories(apps, schema_editor):
    category = apps.get_model("catalog", "Category")
    names = ("教科書與參考書", "考試與語言學習", "文學與小說", "漫畫與輕小說",
             "童書", "商管與科技", "人文與生活", "其他")
    category.objects.using(schema_editor.connection.alias).bulk_create(
        [category(pk=index, name=name) for index, name in enumerate(names, 1)],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]
    operations = [migrations.RunPython(seed_categories, migrations.RunPython.noop)]
