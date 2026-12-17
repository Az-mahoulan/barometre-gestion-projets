from django.urls import path

from . import entry_views, views

urlpatterns = [
    path("tasks/", views.TaskListCreateView.as_view(), name="task-list"),
    path("tasks/<int:pk>/status/", views.TaskStatusView.as_view(), name="task-status"),
    path("tasks/<int:pk>/remind/", views.TaskRemindView.as_view(), name="task-remind"),
    path("projects/<int:pk>/milestones/", entry_views.MilestoneCreateView.as_view(), name="milestone-create"),
    path("milestones/<int:pk>/", entry_views.MilestoneView.as_view(), name="milestone"),
    path("projects/<int:pk>/deliverables/", entry_views.DeliverableCreateView.as_view(), name="deliverable-create"),
    path("deliverables/<int:pk>/", entry_views.DeliverableView.as_view(), name="deliverable"),
    path("projects/<int:pk>/tasks/", entry_views.TaskCreateView.as_view(), name="project-task-create"),
    path("tasks/<int:pk>/", entry_views.TaskEditView.as_view(), name="task-edit"),
    path("projects/<int:pk>/activities/", entry_views.ActivityCreateView.as_view(), name="activity-create"),
    path("activities/<int:pk>/", entry_views.ActivityEditView.as_view(), name="activity"),
    path("projects/<int:pk>/key-dates/", entry_views.KeyDateCreateView.as_view(), name="key-date-create"),
    path("key-dates/<int:pk>/", entry_views.KeyDateEditView.as_view(), name="key-date"),
    path("events/", entry_views.EventCreateView.as_view(), name="event-create"),
    path("events/<int:pk>/", entry_views.EventEditView.as_view(), name="event"),
]
