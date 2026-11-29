import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone

class Repertoire(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    color = models.CharField(max_length=5,choices=[('white','Белые'),('black','Чёрные')])
    source = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

class Chapter(models.Model):
    repertoire = models.ForeignKey(Repertoire,on_delete=models.CASCADE,related_name='chapters')
    title = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    class Meta:
        ordering = ['order','id']

class Node(models.Model):
    title = models.CharField(max_length=200, blank=True)
    chapter = models.ForeignKey(Chapter,on_delete=models.CASCADE,related_name='nodes')
    parent = models.ForeignKey('self',null=True,blank=True,on_delete=models.CASCADE,related_name='children')
    fen = models.CharField(max_length=120)
    uci = models.CharField(max_length=5,blank=True)
    san = models.CharField(max_length=20,blank=True)
    comment = models.TextField(blank=True)
    depth = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=0)
    class Meta:
        ordering = ['order','id']

class Progress(models.Model):
    """Spaced-repetition schedule for a complete variant (its leaf node)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    node = models.ForeignKey(Node,on_delete=models.CASCADE)
    card = models.JSONField(default=dict)
    due = models.DateTimeField(default=timezone.now)
    reviews = models.PositiveIntegerField(default=0)
    review_level = models.PositiveSmallIntegerField(default=0)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','node'],name='one_progress_per_node')]

class TrainingSession(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    repertoire = models.ForeignKey(Repertoire,on_delete=models.CASCADE)
    scope_chapter = models.ForeignKey(Chapter, null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    all_courses = models.BooleanField(default=False)
    mode = models.CharField(max_length=10,default='review')
    queue = models.JSONField(default=list)
    cursor = models.PositiveIntegerField(default=0)
    line_index = models.PositiveIntegerField(default=0)
    variant_complete = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=0)
    failed = models.BooleanField(default=False)
    answered = models.BooleanField(default=False)
    chosen = models.CharField(max_length=5,blank=True)
    time_remaining_ms = models.PositiveIntegerField(default=30000)
    timer_started_at = models.DateTimeField(null=True, blank=True)
    paused = models.BooleanField(default=False)
    wrong_attempts = models.PositiveSmallIntegerField(default=0)
    reveal_reason = models.CharField(max_length=12, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class Attempt(models.Model):
    session = models.ForeignKey(TrainingSession,on_delete=models.CASCADE,related_name='attempts')
    node = models.ForeignKey(Node,on_delete=models.CASCADE)
    request_id = models.UUIDField()
    action = models.CharField(max_length=12)
    move = models.CharField(max_length=5,blank=True)
    correct = models.BooleanField(default=False)
    rating = models.PositiveSmallIntegerField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['session','request_id'],name='one_action_per_request')]
