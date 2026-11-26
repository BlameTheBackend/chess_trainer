from django.utils import timezone

from .models import Node, Progress


def variant_statistics(user, chapters):
    """Each playable leaf has its own schedule, including shared PGN prefixes."""
    chapter_ids = [chapter.pk for chapter in chapters]
    result = {pk: {'total': 0, 'variants': 0, 'due': 0, 'learned': 0, 'percent': 0}
              for pk in chapter_ids}
    if not chapter_ids:
        return result
    now = timezone.now()
    progress = {node_id: (reviews > 0, due <= now)
                for node_id, reviews, due in Progress.objects.filter(
                    user=user, node__chapter_id__in=chapter_ids).values_list('node_id', 'reviews', 'due')}
    for node_id, chapter_id in Node.objects.filter(
            chapter_id__in=chapter_ids, children__isnull=True, depth__gt=0
            ).order_by().values_list('id', 'chapter_id'):
        reviewed, due = progress.get(node_id, (False, False))
        stats = result[chapter_id]
        stats['total'] += 1
        stats['variants'] += 1
        stats['due'] += int(due)
        stats['learned'] += int(reviewed)
    for stats in result.values():
        stats['percent'] = round(100 * stats['learned'] / stats['total']) if stats['total'] else 0
    return result
