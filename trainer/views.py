import json
import uuid
from pathlib import Path
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
import chess
from .forms import ImportForm
from .models import Repertoire, Chapter, Progress, TrainingSession, Node, Attempt
from .services import import_repertoire, session_data, node_data
from .statistics import variant_statistics
from .training import sync_clock, freeze_clock, reveal_answer, session_line, start_variant, advance_line, MAX_WRONG_ATTEMPTS

def signup(request):
    form = UserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        login(request,form.save(),backend='django.contrib.auth.backends.ModelBackend')
        return redirect('home')
    return render(request,'registration/signup.html',{'form':form})

@login_required
def analysis(request):
    return render(request, 'trainer/analysis.html')

@login_required
def home(request):
    reps = list(Repertoire.objects.filter(owner=request.user))
    chapters = list(Chapter.objects.filter(repertoire__owner=request.user))
    stats = variant_statistics(request.user, chapters)
    reps_by_id = {rep.pk: rep for rep in reps}
    for rep in reps:
        rep.variants = rep.due = rep.learned = 0
    for item in chapters:
        rep = reps_by_id[item.repertoire_id]
        rep.variants += stats[item.pk]['total']
        rep.due += stats[item.pk]['due']
        rep.learned += stats[item.pk]['learned']
    for rep in reps:
        rep.percent = round(100 * rep.learned / rep.variants) if rep.variants else 0
    due_courses = sum(bool(rep.due) for rep in reps)
    due_only = request.GET.get('filter') == 'due'
    if due_only:
        reps = [rep for rep in reps if rep.due]
    active = TrainingSession.objects.filter(user=request.user).order_by('-created_at')[:20]
    active = next((s for s in active if s.cursor < len(s.queue)),None)
    return render(request,'trainer/home.html',{'reps':reps,'due':sum(item['due'] for item in stats.values()),'learned':sum(item['learned'] for item in stats.values()),'total':sum(item['total'] for item in stats.values()),'active':active,'due_courses':due_courses,'due_only':due_only,'course_count':len(reps_by_id)})

@login_required
@require_POST
@transaction.atomic
def start_all(request):
    cards = Progress.objects.filter(user=request.user, node__chapter__repertoire__owner=request.user,
                                    node__depth__gt=0, node__children__isnull=True,
                                    due__lte=timezone.now()).order_by('due', 'id')
    queue = list(cards.values_list('node_id', flat=True))
    if not queue:
        messages.info(request, 'На сегодня всё повторено.')
        return redirect('home')
    rep = Node.objects.select_related('chapter__repertoire').get(pk=queue[0]).chapter.repertoire
    session = TrainingSession.objects.create(user=request.user, repertoire=rep, queue=queue, all_courses=True)
    start_variant(session)
    session.save()
    return redirect('session', pk=session.pk)

@login_required
def import_pgn(request):
    form = ImportForm(request.POST or None,request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        try:
            rep = import_repertoire(request.user,form.cleaned_data['title'],form.cleaned_data['color'],form.cleaned_data['pgn'])
        except ValueError as e:
            form.add_error(None,str(e))
        else:
            messages.success(request,'Репертуар импортирован. Можно начинать изучение.')
            return redirect('repertoire',pk=rep.pk)
    return render(request,'trainer/import.html',{'form':form})

@login_required
@require_POST
def demo(request):
    rep = import_repertoire(request.user,'Итальянская партия','white',(Path(settings.BASE_DIR)/'examples/italian.pgn').read_text(encoding='utf-8'))
    return redirect('repertoire',pk=rep.pk)

@login_required
def repertoire(request,pk):
    rep = get_object_or_404(Repertoire,pk=pk,owner=request.user)
    chapters = list(rep.chapters.all())
    stats = variant_statistics(request.user, chapters)
    for item in chapters:
        for field, value in stats[item.pk].items():
            setattr(item, field, value)
    return render(request,'trainer/repertoire.html',{'rep':rep,'chapters':chapters,'due':sum(c.due for c in chapters),'total':sum(c.total for c in chapters),'learned':sum(c.learned for c in chapters)})

@login_required
def chapter(request, pk, chapter_pk):
    rep = get_object_or_404(Repertoire, pk=pk, owner=request.user)
    selected = get_object_or_404(Chapter, pk=chapter_pk, repertoire=rep)
    nodes = {n.id: n for n in selected.nodes.all()}
    parents = {n.parent_id for n in nodes.values()}
    progress_by_node = {p.node_id: p for p in Progress.objects.filter(user=request.user, node__chapter=selected)}
    variants = []
    # Follow PGN branch order, preserving main lines before side variations.
    children = {}
    for node in nodes.values():
        children.setdefault(node.parent_id, []).append(node)
    stack = list(reversed(children.get(None, [])))
    now = timezone.now()
    while stack:
        node = stack.pop()
        stack.extend(reversed(children.get(node.id, [])))
        if node.id in parents:
            continue
        line = variation_line(nodes, node)
        progress = progress_by_node.get(node.id)
        preview = []
        for index, move in enumerate(line[1:]):
            before = line[index].fen.split()
            if before[1] == 'w' or index == 0:
                preview.append(f'{before[5]}{"." if before[1] == "w" else "..."}{move.san}')
            else:
                preview.append(move.san)
        variants.append({'id': node.id, 'number': len(variants) + 1,
            'title': line[0].title, 'introduction': node.depth == 0,
            'preview': ' '.join(preview),
            'depth': node.depth, 'total': int(progress is not None),
            'learned': int(bool(progress and progress.reviews)),
            'due': bool(node.depth > 0 and progress and progress.due <= now),
            'percent': 100 if progress and progress.reviews else 0})
    playable = [variant for variant in variants if not variant['introduction']]
    due = sum(variant['due'] for variant in playable)
    all_reviewed = bool(playable) and all(variant['learned'] for variant in playable)
    next_review = min((progress_by_node[variant['id']].due for variant in playable), default=None) if all_reviewed and not due else None
    return render(request, 'trainer/chapter.html', {
        'rep': rep, 'chapter': selected, 'variants': variants,
        'total': len(playable), 'due': due, 'next_review': next_review, 'now': now,
    })

def variation_line(nodes, leaf):
    line = [leaf]
    while line[-1].parent_id:
        line.append(nodes[line[-1].parent_id])
    return list(reversed(line))


def next_information_url(chapter, leaf):
    children = {}
    for node in chapter.nodes.all():
        children.setdefault(node.parent_id, []).append(node)
    stack = list(reversed(children.get(None, [])))
    found = False
    while stack:
        node = stack.pop()
        descendants = children.get(node.pk, [])
        stack.extend(reversed(descendants))
        if descendants:
            continue
        if found:
            from django.urls import reverse
            return reverse('variation', args=[chapter.repertoire_id, chapter.pk, node.pk])
        found = node.pk == leaf.pk
    return None


@login_required
def variation(request, pk, chapter_pk, node_pk):
    rep = get_object_or_404(Repertoire, pk=pk, owner=request.user)
    selected = get_object_or_404(Chapter, pk=chapter_pk, repertoire=rep)
    leaf = get_object_or_404(Node, pk=node_pk, chapter=selected, children__isnull=True)
    nodes = {n.id: n for n in selected.nodes.all()}
    line = variation_line(nodes, leaf)
    moves = []
    for index, node in enumerate(line[1:]):
        before = line[index].fen.split()
        white = before[1] == 'w'
        moves.append({'node': node, 'number': before[5], 'white': white,
                      'starts_number': white or index == 0 or bool(line[index].comment)})
    progress = Progress.objects.filter(user=request.user, node=leaf).first()
    return render(request, 'trainer/variation.html', {
        'rep': rep, 'chapter': selected, 'leaf': leaf,
        'variation_title': line[0].title or selected.title,
        'moves': moves, 'introduction': line[0].comment,
        'chapters': [{'id': selected.id, 'title': selected.title, 'nodes': [node_data(n) for n in line]}],
        'total': len(moves), 'due': bool(moves and progress and progress.due <= timezone.now()),
        'studied': bool(progress and progress.reviews),
        'information_next_url': next_information_url(selected, leaf) if not moves else None,
    })


@login_required
@require_POST
@transaction.atomic
def complete_information(request, pk, chapter_pk, node_pk):
    rep = get_object_or_404(Repertoire, pk=pk, owner=request.user)
    selected = get_object_or_404(Chapter, pk=chapter_pk, repertoire=rep)
    leaf = get_object_or_404(Node, pk=node_pk, chapter=selected,
                            parent__isnull=True, children__isnull=True, depth=0)
    progress, _ = Progress.objects.get_or_create(user=request.user, node=leaf,
                                                defaults={'reviews': 1})
    if not progress.reviews:
        progress.reviews = 1
        progress.save(update_fields=['reviews'])
    next_url = next_information_url(selected, leaf)
    if 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({'studied': True, 'next_url': next_url})
    return redirect(next_url) if next_url else redirect('chapter', pk=pk, chapter_pk=chapter_pk)

@login_required
def export_pgn(request,pk):
    rep = get_object_or_404(Repertoire,pk=pk,owner=request.user)
    response = HttpResponse(rep.source,content_type='application/x-chess-pgn; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="repertoire.pgn"'
    return response

@login_required
@transaction.atomic
def delete_repertoire(request, pk):
    rep = get_object_or_404(Repertoire, pk=pk, owner=request.user)
    if request.method == 'POST':
        # Avoid recursive cascades on long PGN lines; rollback is atomic.
        Node.objects.filter(chapter__repertoire=rep).update(parent=None)
        title = rep.title
        rep.delete()
        messages.success(request, f'Репертуар «{title}» удалён.')
        return redirect('home')
    if request.method != 'GET':
        return HttpResponse(status=405)
    return render(request, 'trainer/delete_repertoire.html', {'rep': rep})

@login_required
@require_POST
def start(request,pk):
    rep = get_object_or_404(Repertoire,pk=pk,owner=request.user)
    mode = request.POST.get('mode','review')
    if mode not in ('review','learn'):
        return HttpResponse(status=400)
    cards = Progress.objects.filter(user=request.user,node__chapter__repertoire=rep,node__depth__gt=0)
    selected = None
    if request.POST.get('chapter'):
        try:
            chapter_pk = int(request.POST['chapter'])
        except (ValueError, TypeError):
            return HttpResponse(status=400)
        selected = get_object_or_404(Chapter, pk=chapter_pk, repertoire=rep)
        cards = cards.filter(node__chapter=selected)
    selected_variant = None
    if request.POST.get('variant'):
        try:
            variant_pk = int(request.POST['variant'])
        except (ValueError, TypeError):
            return HttpResponse(status=400)
        variants = Node.objects.filter(chapter__repertoire=rep, children__isnull=True)
        if selected:
            variants = variants.filter(chapter=selected)
        selected_variant = get_object_or_404(variants, pk=variant_pk)
        selected = selected_variant.chapter
        cards = cards.filter(node=selected_variant)
    if mode == 'review' and not selected_variant:
        cards = cards.filter(due__lte=timezone.now()).order_by('due','id')
    else:
        cards = cards.order_by('node__chapter__order','node_id')
    queue = list(cards.values_list('node_id',flat=True)[:30])
    if not queue:
        messages.info(request,'На сегодня всё повторено. Можно свободно изучать варианты.')
        if selected_variant:
            return redirect('variation', pk=pk, chapter_pk=selected.pk, node_pk=selected_variant.pk)
        if selected:
            return redirect('chapter', pk=pk, chapter_pk=selected.pk)
        return redirect('repertoire',pk=pk)
    s = TrainingSession.objects.create(user=request.user,repertoire=rep,queue=queue,mode=mode,scope_chapter=selected)
    start_variant(s)
    s.save()
    return redirect('session',pk=s.pk)

@login_required
def session_page(request,pk):
    s = get_object_or_404(TrainingSession,pk=pk,user=request.user)
    return render(request,'trainer/session.html',{'session':s})

@login_required
@transaction.atomic
def state(request,pk):
    s = get_object_or_404(TrainingSession.objects.select_for_update(),pk=pk,user=request.user)
    sync_clock(s)
    return JsonResponse(session_data(s))

@login_required
@require_POST
@transaction.atomic
def action(request,pk):
    s = get_object_or_404(TrainingSession.objects.select_for_update(),pk=pk,user=request.user)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError('Expected an object')
        request_id = uuid.UUID(data['request_id'])
        revision = int(data['revision'])
        kind = data['action']
    except (ValueError,KeyError,TypeError):
        return JsonResponse({'error':'Некорректный запрос.'},status=400)
    if Attempt.objects.filter(session=s,request_id=request_id).exists():
        sync_clock(s)
        return JsonResponse(session_data(s))
    if kind not in ('move', 'hint', 'continue', 'pause', 'resume', 'timeout'):
        return JsonResponse({'error':'Действие сейчас недоступно.'},status=400)
    if sync_clock(s):
        return JsonResponse(session_data(s))
    if revision != s.revision:
        return JsonResponse({'error':'Состояние изменилось. Обновляем доску.','state':session_data(s)},status=409)
    if s.cursor >= len(s.queue):
        return JsonResponse(session_data(s))
    line = session_line(s)
    node = line[s.line_index]
    if s.paused and kind != 'resume':
        return JsonResponse({'error':'Сессия на паузе.','state':session_data(s)},status=409)
    correct, rating, move = False, None, ''
    incorrect_played = None
    replies = []
    if kind == 'timeout':
        return JsonResponse(session_data(s))
    if kind == 'move' and not s.answered:
        move = str(data.get('move',''))
        try:
            parsed = chess.Move.from_uci(move)
        except ValueError:
            return JsonResponse({'error':'Некорректная запись хода.'},status=400)
        if parsed not in chess.Board(node.fen).legal_moves:
            return JsonResponse({'error':'Этот ход невозможен по правилам шахмат.'},status=400)
        correct = line[s.line_index+1].uci == move
        if correct:
            freeze_clock(s)
            s.answered = True
            s.chosen = move
        else:
            incorrect_board = chess.Board(node.fen)
            incorrect_board.push(parsed)
            incorrect_played = {'fen': incorrect_board.fen(), 'uci': move}
            s.failed = True
            s.wrong_attempts += 1
            if s.wrong_attempts >= MAX_WRONG_ATTEMPTS:
                reveal_answer(s, 'attempts')
    elif kind == 'hint' and not s.answered:
        reveal_answer(s, 'hint')
    elif kind == 'pause' and s.mode == 'review' and not s.answered and not s.paused:
        freeze_clock(s)
        s.paused = True
    elif kind == 'resume' and s.paused:
        s.paused = False
        s.timer_started_at = timezone.now()
    elif kind == 'continue' and s.answered:
        replies, rating = advance_line(s)
    else:
        return JsonResponse({'error':'Действие сейчас недоступно.'},status=400)
    Attempt.objects.create(session=s,node=node,request_id=request_id,action=kind,move=move,correct=correct,rating=rating)
    s.revision += 1
    s.save()
    result = session_data(s)
    if incorrect_played:
        result['incorrect_played'] = incorrect_played
    if replies:
        result['replies'] = [node_data(reply) for reply in replies]
    return JsonResponse(result)
