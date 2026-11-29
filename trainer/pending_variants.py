from django.urls import reverse
from django.utils import timezone

from .models import Node, Progress


def next_pending_variant(session, pending=None):
    if session.cursor + 1 < len(session.queue):
        node = Node.objects.select_related('chapter').get(pk=session.queue[session.cursor + 1], chapter__repertoire__owner=session.user)
        return {'id': node.pk, 'information': False,
                'url': reverse('variation', args=[node.chapter.repertoire_id, node.chapter_id, node.pk])}
    if session.all_courses:
        return None
    pending = pending if pending is not None else pending_variants(session)
    current = session.queue[session.cursor] if session.cursor < len(session.queue) else None
    candidates = []
    current_order = pending.get('current_order')
    for chapter in pending['chapters']:
        for variant in chapter['variants']:
            if variant['id'] != current:
                candidate = {'id': variant['id'], 'information': variant['status'] == 'information', 'url': variant['url']}
                candidates.append(candidate)
                if current_order and [chapter['order'], variant['number']] > current_order:
                    return candidate
    return candidates[0] if candidates else None


def pending_variants(session):
    """Return every pending lesson in the launch scope, not just its quiz queue."""
    from .models import Chapter
    chapters = Chapter.objects.filter(repertoire__owner=session.user).order_by('repertoire_id', 'order', 'id') if session.all_courses else session.repertoire.chapters.all()
    if session.scope_chapter_id:
        chapters = chapters.filter(pk=session.scope_chapter_id)
    chapters = list(chapters.values('id', 'title', 'repertoire_id', 'repertoire__title'))
    chapter_ids = [chapter['id'] for chapter in chapters]
    progress = {node_id: (reviews, due) for node_id, reviews, due in Progress.objects.filter(
        user=session.user, node__chapter_id__in=chapter_ids).values_list('node_id', 'reviews', 'due')}
    children = {}
    for node in Node.objects.filter(chapter_id__in=chapter_ids).values('id', 'parent_id', 'chapter_id', 'title', 'depth'):
        children.setdefault(node['parent_id'], []).append(node)
    completed = set(session.queue[:session.cursor])
    queued = set(session.queue[session.cursor:]) if session.all_courses else None
    current = session.queue[session.cursor] if session.cursor < len(session.queue) else None
    if session.variant_complete and current:
        completed.add(current)
    now = timezone.now()
    groups = {chapter['id']: {**chapter, 'order': index, 'variants': []} for index, chapter in enumerate(chapters)}
    numbers = {chapter['id']: 0 for chapter in chapters}
    current_order = None
    stack = [(root, root['title']) for root in reversed(children.get(None, []))]
    while stack:
        node, title = stack.pop()
        descendants = children.get(node['id'], [])
        if descendants:
            stack.extend((child, title) for child in reversed(descendants))
            continue
        chapter_id = node['chapter_id']
        numbers[chapter_id] += 1
        if node['id'] == current:
            current_order = [groups[chapter_id]['order'], numbers[chapter_id]]
        previous = progress.get(node['id'])
        information = node['depth'] == 0
        if session.all_courses and node['id'] not in queued:
            continue
        if node['id'] in completed or (not information and previous is None):
            continue
        if previous and previous[0] and (information or previous[1] > now):
            continue
        groups[chapter_id]['variants'].append({
            'id': node['id'], 'number': numbers[chapter_id],
            'title': title or f'Вариант {numbers[chapter_id]}',
            'status': 'information' if information else 'new' if not previous or not previous[0] else 'review',
            'current': node['id'] == current,
            'url': reverse('variation', args=[groups[chapter_id]['repertoire_id'], chapter_id, node['id']]),
        })
    return {
        'scope': 'all' if session.all_courses else 'chapter' if session.scope_chapter_id else 'course',
        'current_order': current_order,
        'title': 'Все курсы' if session.all_courses else chapters[0]['title'] if session.scope_chapter_id and chapters else session.repertoire.title,
        'chapters': [group for group in groups.values() if group['variants']],
        'count': sum(len(group['variants']) for group in groups.values()),
    }
