from django.contrib import admin
from django.urls import path, include
from trainer import views
urlpatterns = [path('admin/',admin.site.urls),path('accounts/',include('django.contrib.auth.urls')),path('accounts/signup/',views.signup,name='signup'),path('',views.home,name='home'),path('import/',views.import_pgn,name='import'),path('demo/',views.demo,name='demo'),path('repertoire/<int:pk>/',views.repertoire,name='repertoire'),path('repertoire/<int:pk>/export/',views.export_pgn,name='export'),path('repertoire/<int:pk>/start/',views.start,name='start'),path('session/<uuid:pk>/',views.session_page,name='session'),path('session/<uuid:pk>/state/',views.state,name='state'),path('session/<uuid:pk>/action/',views.action,name='action')]

urlpatterns += [path('accounts/', include('allauth.urls'))]
urlpatterns += [path('repertoire/<int:pk>/chapter/<int:chapter_pk>/', views.chapter, name='chapter')]
urlpatterns += [path('repertoire/<int:pk>/chapter/<int:chapter_pk>/variation/<int:node_pk>/', views.variation, name='variation')]
urlpatterns += [path('repertoire/<int:pk>/chapter/<int:chapter_pk>/variation/<int:node_pk>/complete/', views.complete_information, name='complete_information')]
urlpatterns += [path('repertoire/<int:pk>/delete/', views.delete_repertoire, name='delete_repertoire')]
urlpatterns += [path('analysis/', views.analysis, name='analysis')]
urlpatterns += [path('start-all/', views.start_all, name='start_all')]
