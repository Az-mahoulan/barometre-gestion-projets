"""Saisie des jalons et des livrables d'un projet (responsable du projet ou administrateur)."""

from datetime import datetime, time

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User

from .access import can_manage_project, visible_projects
from .models import (
    ActivityLog,
    CalendarEvent,
    Deliverable,
    Milestone,
    Project,
    ProjectActivity,
    ProjectKeyDate,
    Task,
)


def _check_dates(project: Project, day, field: str):
    """Une échéance doit tomber pendant le projet (du début à la fin prévue)."""
    if day is not None and not (project.start_date <= day <= project.end_date):
        raise serializers.ValidationError(
            {field: f"La date doit être comprise entre le début ({project.start_date:%d/%m/%Y}) et la fin prévue ({project.end_date:%d/%m/%Y}) du projet."}
        )


class MilestoneSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    due_date = serializers.DateField()
    achieved_on = serializers.DateField(required=False, allow_null=True)
    depends_on = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, max_length=50)


class DeliverableSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    due_date = serializers.DateField()
    delivered_on = serializers.DateField(required=False, allow_null=True)


def _project_for(user, pk) -> Project:
    project = get_object_or_404(visible_projects(user), pk=pk)
    if not can_manage_project(user, project):
        raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier ses jalons et livrables.")
    return project


def _log(project, user, message):
    ActivityLog.objects.create(project=project, actor=user, message=f"{user.display_name} {message}")


def _set_dependencies(milestone: Milestone, ids: list[int]):
    """Dépendances : jalons du même projet, jamais lui-même, sans boucle (A dépend de B qui dépend de A)."""
    ids = set(ids) - {milestone.id}
    others = {m.id: m for m in Milestone.objects.filter(project=milestone.project, id__in=ids).prefetch_related("depends_on")}
    if len(others) != len(ids):
        raise serializers.ValidationError({"depends_on": "Un jalon ne peut dépendre que d'autres jalons du même projet."})
    # Refus des boucles : aucun des jalons choisis ne doit dépendre (même indirectement) de celui-ci.
    graph = {m.id: {d.id for d in m.depends_on.all()} for m in Milestone.objects.filter(project=milestone.project).prefetch_related("depends_on")}
    graph[milestone.id] = ids
    seen, stack = set(), list(ids)
    while stack:
        cur = stack.pop()
        if cur == milestone.id:
            raise serializers.ValidationError({"depends_on": "Ces dépendances formeraient une boucle entre jalons."})
        if cur not in seen:
            seen.add(cur)
            stack.extend(graph.get(cur, ()))
    milestone.depends_on.set(others.values())


class MilestoneCreateView(APIView):
    @extend_schema(request=MilestoneSerializer, responses={201: serializers.DictField()})
    def post(self, request, pk):
        project = _project_for(request.user, pk)
        data = MilestoneSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        _check_dates(project, d["due_date"], "due_date")
        m = Milestone.objects.create(project=project, name=d["name"], due_date=d["due_date"], achieved_on=d.get("achieved_on"))
        if d.get("depends_on"):
            _set_dependencies(m, d["depends_on"])
        _log(project, request.user, f"a ajouté le jalon « {m.name} »")
        return Response({"id": m.id}, status=status.HTTP_201_CREATED)


class MilestoneView(APIView):
    def _get(self, request, pk) -> Milestone:
        m = get_object_or_404(Milestone.objects.select_related("project"), pk=pk, project__in=visible_projects(request.user))
        if not can_manage_project(request.user, m.project):
            raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier ses jalons.")
        return m

    @extend_schema(request=MilestoneSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        m = self._get(request, pk)
        data = MilestoneSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if "due_date" in d:
            _check_dates(m.project, d["due_date"], "due_date")
        was_achieved = m.is_achieved
        for k in ("name", "due_date", "achieved_on"):
            if k in d:
                setattr(m, k, d[k])
        m.save()
        if "depends_on" in d:
            _set_dependencies(m, d["depends_on"])
        if not was_achieved and m.is_achieved:
            _log(m.project, request.user, f"a marqué le jalon « {m.name} » comme atteint")
        elif was_achieved and not m.is_achieved:
            _log(m.project, request.user, f"a rouvert le jalon « {m.name} »")
        else:
            _log(m.project, request.user, f"a modifié le jalon « {m.name} »")
        return Response({"id": m.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        m = self._get(request, pk)
        _log(m.project, request.user, f"a supprimé le jalon « {m.name} »")
        m.delete()  # les activités rattachées perdent simplement leur jalon (SET_NULL)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeliverableCreateView(APIView):
    @extend_schema(request=DeliverableSerializer, responses={201: serializers.DictField()})
    def post(self, request, pk):
        project = _project_for(request.user, pk)
        data = DeliverableSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        _check_dates(project, d["due_date"], "due_date")
        x = Deliverable.objects.create(project=project, **d)
        _log(project, request.user, f"a ajouté le livrable « {x.name} »")
        return Response({"id": x.id}, status=status.HTTP_201_CREATED)


class DeliverableView(APIView):
    def _get(self, request, pk) -> Deliverable:
        x = get_object_or_404(Deliverable.objects.select_related("project"), pk=pk, project__in=visible_projects(request.user))
        if not can_manage_project(request.user, x.project):
            raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier ses livrables.")
        return x

    @extend_schema(request=DeliverableSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        x = self._get(request, pk)
        data = DeliverableSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if "due_date" in d:
            _check_dates(x.project, d["due_date"], "due_date")
        was = x.is_delivered
        for k, v in d.items():
            setattr(x, k, v)
        x.save()
        if not was and x.is_delivered:
            _log(x.project, request.user, f"a remis le livrable « {x.name} »")
        else:
            _log(x.project, request.user, f"a modifié le livrable « {x.name} »")
        return Response({"id": x.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        x = self._get(request, pk)
        _log(x.project, request.user, f"a supprimé le livrable « {x.name} »")
        x.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ Tâches, activités et dates clés


class TaskWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    due_date = serializers.DateField()
    priority = serializers.ChoiceField(choices=Task.Priority.choices, required=False)
    activity = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    assignee = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class ActivityWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    milestone = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class KeyDateWriteSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=120)
    date = serializers.DateField()


def _resolve_task_links(project: Project, d: dict) -> dict:
    """Activité du même projet, responsable actif : sinon erreur claire."""
    out = {}
    if "activity" in d:
        act = d["activity"]
        if act is not None and not ProjectActivity.objects.filter(pk=act, project=project).exists():
            raise serializers.ValidationError({"activity": "Cette activité n'appartient pas à ce projet."})
        out["activity_id"] = act
    if "assignee" in d:
        who = d["assignee"]
        if who is not None and not User.objects.filter(pk=who, is_active=True).exists():
            raise serializers.ValidationError({"assignee": "Personne inconnue ou compte suspendu."})
        out["assignee_id"] = who
    return out


class TaskCreateView(APIView):
    @extend_schema(request=TaskWriteSerializer, responses={201: serializers.DictField()})
    def post(self, request, pk):
        project = _project_for(request.user, pk)
        data = TaskWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        _check_dates(project, d["due_date"], "due_date")
        t = Task.objects.create(project=project, title=d["title"], due_date=d["due_date"], priority=d.get("priority", Task.Priority.NORMAL),
                                **_resolve_task_links(project, d))
        _log(project, request.user, f"a ajouté la tâche « {t.title} »")
        return Response({"id": t.id}, status=status.HTTP_201_CREATED)


class TaskEditView(APIView):
    def _get(self, request, pk) -> Task:
        t = get_object_or_404(Task.objects.select_related("project"), pk=pk, project__in=visible_projects(request.user))
        if not can_manage_project(request.user, t.project):
            raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier cette tâche.")
        return t

    @extend_schema(request=TaskWriteSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        t = self._get(request, pk)
        data = TaskWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if "due_date" in d:
            _check_dates(t.project, d["due_date"], "due_date")
        for k in ("title", "due_date", "priority"):
            if k in d:
                setattr(t, k, d[k])
        for k, v in _resolve_task_links(t.project, d).items():
            setattr(t, k, v)
        t.save()
        _log(t.project, request.user, f"a modifié la tâche « {t.title} »")
        return Response({"id": t.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        t = self._get(request, pk)
        _log(t.project, request.user, f"a supprimé la tâche « {t.title} »")
        t.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _check_activity(project: Project, d: dict, current: ProjectActivity | None = None):
    start = d.get("start_date", current.start_date if current else None)
    end = d.get("end_date", current.end_date if current else None)
    _check_dates(project, start, "start_date")
    _check_dates(project, end, "end_date")
    if start and end and start > end:
        raise serializers.ValidationError({"end_date": "La fin doit être après le début."})
    if d.get("milestone") is not None and not Milestone.objects.filter(pk=d["milestone"], project=project).exists():
        raise serializers.ValidationError({"milestone": "Ce jalon n'appartient pas à ce projet."})


class ActivityCreateView(APIView):
    @extend_schema(request=ActivityWriteSerializer, responses={201: serializers.DictField()})
    def post(self, request, pk):
        project = _project_for(request.user, pk)
        data = ActivityWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        _check_activity(project, d)
        a = ProjectActivity.objects.create(project=project, name=d["name"], start_date=d["start_date"], end_date=d["end_date"],
                                           milestone_id=d.get("milestone"))
        _log(project, request.user, f"a ajouté l'activité « {a.name} »")
        return Response({"id": a.id}, status=status.HTTP_201_CREATED)


class ActivityEditView(APIView):
    def _get(self, request, pk) -> ProjectActivity:
        a = get_object_or_404(ProjectActivity.objects.select_related("project"), pk=pk, project__in=visible_projects(request.user))
        if not can_manage_project(request.user, a.project):
            raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier ses activités.")
        return a

    @extend_schema(request=ActivityWriteSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        a = self._get(request, pk)
        data = ActivityWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        _check_activity(a.project, d, a)
        for k in ("name", "start_date", "end_date"):
            if k in d:
                setattr(a, k, d[k])
        if "milestone" in d:
            a.milestone_id = d["milestone"]
        a.save()
        _log(a.project, request.user, f"a modifié l'activité « {a.name} »")
        return Response({"id": a.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        a = self._get(request, pk)
        _log(a.project, request.user, f"a supprimé l'activité « {a.name} »")
        a.delete()  # ses tâches restent, sans activité (SET_NULL)
        return Response(status=status.HTTP_204_NO_CONTENT)


class KeyDateCreateView(APIView):
    @extend_schema(request=KeyDateWriteSerializer, responses={201: serializers.DictField()})
    def post(self, request, pk):
        project = _project_for(request.user, pk)
        data = KeyDateWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        k = ProjectKeyDate.objects.create(project=project, **data.validated_data)
        _log(project, request.user, f"a ajouté la date clé « {k.label} »")
        return Response({"id": k.id}, status=status.HTTP_201_CREATED)


class KeyDateEditView(APIView):
    def _get(self, request, pk) -> ProjectKeyDate:
        k = get_object_or_404(ProjectKeyDate.objects.select_related("project"), pk=pk, project__in=visible_projects(request.user))
        if not can_manage_project(request.user, k.project):
            raise PermissionDenied("Seul le responsable du projet (ou un administrateur) peut modifier ses dates clés.")
        return k

    @extend_schema(request=KeyDateWriteSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        k = self._get(request, pk)
        data = KeyDateWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        for f, v in data.validated_data.items():
            setattr(k, f, v)
        k.save()
        _log(k.project, request.user, f"a modifié la date clé « {k.label} »")
        return Response({"id": k.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        k = self._get(request, pk)
        _log(k.project, request.user, f"a supprimé la date clé « {k.label} »")
        k.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------------------------------------- Réunions


class EventWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    kind = serializers.ChoiceField(choices=CalendarEvent.Kind.choices, required=False)
    date = serializers.DateField()
    time = serializers.TimeField(required=False, default=time(9, 0))
    project = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    participants = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, max_length=100)


def _can_edit_event(user, project) -> bool:
    """Réunion d'un projet : son responsable ou un administrateur ; réunion générale : responsables et administrateurs."""
    if user.role == User.Role.MEMBRE:
        return False
    return project is None or can_manage_project(user, project)


def _apply_event(user, event: CalendarEvent, d: dict):
    if "project" in d:
        project = None
        if d["project"] is not None:
            project = visible_projects(user).filter(pk=d["project"]).first()
            if project is None:
                raise serializers.ValidationError({"project": "Projet introuvable ou hors de votre périmètre."})
        if not _can_edit_event(user, project):
            raise PermissionDenied("Vous ne pouvez pas planifier de réunion pour ce projet.")
        event.project = project
    for k in ("title", "kind"):
        if k in d:
            setattr(event, k, d[k])
    if "date" in d or "time" in d:
        current = timezone.localtime(event.starts_at) if event.starts_at else None
        day = d.get("date", current.date() if current else None)
        hour = d.get("time", current.time() if current else time(9, 0))
        event.starts_at = timezone.make_aware(datetime.combine(day, hour), timezone.get_current_timezone())
    event.save()
    if "participants" in d:
        people = list(User.objects.filter(id__in=set(d["participants"]), is_active=True))
        if len(people) != len(set(d["participants"])):
            raise serializers.ValidationError({"participants": "Participant inconnu ou compte suspendu."})
        event.participants.set(people)


class EventCreateView(APIView):
    @extend_schema(request=EventWriteSerializer, responses={201: serializers.DictField()})
    def post(self, request):
        data = EventWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = {"project": None, **data.validated_data}
        if not _can_edit_event(request.user, None) and d["project"] is None:
            raise PermissionDenied("Seuls les responsables et les administrateurs planifient des réunions.")
        event = CalendarEvent(title=d["title"])
        _apply_event(request.user, event, d)
        if event.project:
            _log(event.project, request.user, f"a planifié « {event.title} »")
        return Response({"id": event.id}, status=status.HTTP_201_CREATED)


class EventEditView(APIView):
    def _get(self, request, pk) -> CalendarEvent:
        e = get_object_or_404(CalendarEvent.objects.select_related("project"), pk=pk)
        if e.project_id and not visible_projects(request.user).filter(pk=e.project_id).exists():
            raise PermissionDenied("Réunion hors de votre périmètre.")
        if not _can_edit_event(request.user, e.project):
            raise PermissionDenied("Vous ne pouvez pas modifier cette réunion.")
        return e

    @extend_schema(request=EventWriteSerializer, responses={200: serializers.DictField()})
    def patch(self, request, pk):
        e = self._get(request, pk)
        data = EventWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        _apply_event(request.user, e, data.validated_data)
        return Response({"id": e.id})

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        e = self._get(request, pk)
        if e.project:
            _log(e.project, request.user, f"a annulé « {e.title} »")
        e.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
