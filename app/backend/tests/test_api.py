"""Droits d'accès par rôle et API."""

from datetime import date

import pytest
from django.core.management import call_command

from apps.projects.models import Task

pytestmark = pytest.mark.django_db


def test_dashboard_requires_login(client_for):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/v1/dashboard/").status_code in (401, 403)


def test_admin_sees_every_project(admin, project, make_project, other_boss, client_for):
    make_project(other_boss, name="Projet d'un autre")
    data = client_for(admin).get("/api/v1/dashboard/").json()
    assert {p["name"] for p in data["projects"]} == {"Projet test", "Projet d'un autre"}
    assert data["scope"] == "all"


def test_responsable_sees_only_own_projects(boss, project, make_project, other_boss, client_for):
    make_project(other_boss, name="Projet d'un autre")
    data = client_for(boss).get("/api/v1/dashboard/").json()
    assert [p["name"] for p in data["projects"]] == ["Projet test"]


def test_membre_sees_only_projects_with_own_tasks(worker, stranger, project, client_for):
    assert len(client_for(worker).get("/api/v1/dashboard/").json()["projects"]) == 1
    assert client_for(stranger).get("/api/v1/dashboard/").json()["projects"] == []


def test_unknown_country_is_rejected(admin, client_for):
    assert client_for(admin).get("/api/v1/dashboard/?country=ZZ").status_code == 400


def test_invalid_period_is_rejected(admin, client_for):
    assert client_for(admin).get("/api/v1/dashboard/?period=decade").status_code == 400


def test_membre_cannot_create_task(worker, project, client_for):
    r = client_for(worker).post("/api/v1/tasks/", {"project": project.id, "title": "X", "due_date": "2026-11-01"}, format="json")
    assert r.status_code == 403


def test_responsable_cannot_create_task_in_foreign_project(other_boss, project, client_for):
    # Le projet n'est pas dans son périmètre : la création est refusée.
    r = client_for(other_boss).post("/api/v1/tasks/", {"project": project.id, "title": "X", "due_date": "2026-11-01"}, format="json")
    assert r.status_code in (400, 403)


def test_responsable_creates_task_in_own_project(boss, project, client_for):
    r = client_for(boss).post("/api/v1/tasks/", {"project": project.id, "title": "Nouvelle", "due_date": "2026-11-01"}, format="json")
    assert r.status_code == 201
    assert Task.objects.filter(title="Nouvelle").exists()


def test_membre_updates_own_task_only(worker, stranger, project, client_for):
    task = Task.objects.get(assignee=worker)
    assert client_for(worker).post(f"/api/v1/tasks/{task.id}/status/", {"status": "doing"}, format="json").status_code == 200
    assert client_for(stranger).post(f"/api/v1/tasks/{task.id}/status/", {"status": "doing"}, format="json").status_code == 404


def test_membre_cannot_approve(worker, project, client_for):
    task = Task.objects.get(assignee=worker)
    r = client_for(worker).post(f"/api/v1/tasks/{task.id}/status/", {"status": "approved"}, format="json")
    assert r.status_code == 403


def test_responsable_can_approve(boss, project, client_for):
    task = Task.objects.get(project=project)
    r = client_for(boss).post(f"/api/v1/tasks/{task.id}/status/", {"status": "approved"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_invalid_status_is_rejected(boss, project, client_for):
    task = Task.objects.get(project=project)
    assert client_for(boss).post(f"/api/v1/tasks/{task.id}/status/", {"status": "nimporte"}, format="json").status_code == 400


def test_status_change_is_logged(boss, project, client_for):
    task = Task.objects.get(project=project)
    client_for(boss).post(f"/api/v1/tasks/{task.id}/status/", {"status": "doing"}, format="json")
    activity = client_for(boss).get("/api/v1/dashboard/").json()["recent_activity"]
    assert activity and "en cours" in activity[0]["message"]


def test_membre_cannot_remind(worker, project, client_for):
    task = Task.objects.get(assignee=worker)
    assert client_for(worker).post(f"/api/v1/tasks/{task.id}/remind/").status_code == 403


def test_activity_must_belong_to_project(boss, project, make_project, client_for):
    other = make_project(boss, name="Autre projet")
    foreign_activity = other.activities.create(name="A", start_date=date(2026, 9, 1), end_date=date(2026, 9, 30))
    r = client_for(boss).post(
        "/api/v1/tasks/", {"project": project.id, "activity": foreign_activity.id, "title": "X", "due_date": "2026-11-01"}, format="json"
    )
    assert r.status_code == 400


def test_login_rejects_bad_credentials(admin):
    from rest_framework.test import APIClient

    assert APIClient().post("/api/v1/auth/login/", {"username": "admin", "password": "mauvais"}, format="json").status_code == 400


def test_login_then_me(admin):
    from rest_framework.test import APIClient

    c = APIClient()
    assert c.post("/api/v1/auth/login/", {"username": "admin", "password": "x-Test-Passw0rd"}, format="json").status_code == 200
    assert c.get("/api/v1/auth/me/").json()["role"] == "admin"


def test_seeded_demo_matches_mockup(admin, client_for, settings):
    from apps.accounts.models import User

    User.objects.all().delete()
    call_command("seed_demo", reset=True, stdout=open("/dev/null", "w"))
    settings.APP_DEMO_TODAY = date(2026, 10, 14)
    data = client_for(User.objects.get(username="admin")).get("/api/v1/dashboard/").json()
    k = data["kpis"]
    assert (k["active_projects"], k["late_projects"], k["completed_projects"], k["milestones_pct"]) == (6, 2, 2, 50)
    assert data["task_progress"]["total"] == 50
    # 10 depuis le 15/10/2026 : la tâche « Rapport d'audit » de démonstration est « en cours » (et non plus en revue).
    assert data["critical_actions"]["total"] == 10
    # Progression des jalons : seules les tâches prévues dans la période du jalon comptent.
    rapport = next(m for p in data["gantt"] if p["name"] == "Audit qualité des données" for m in p["milestones"] if m["name"] == "Rapport d’audit")
    assert (rapport["tasks_complete"], rapport["tasks_total"]) == (3, 5)


def test_admin_account_is_not_listed_as_team_member(admin, worker, client_for):
    names = [m["name"] for m in client_for(admin).get("/api/v1/dashboard/").json()["teams"]["members"]]
    assert "admin" not in names and "worker" in names


def test_health_is_public_and_checks_database():
    from rest_framework.test import APIClient

    r = APIClient().get("/api/v1/health/")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_seed_if_empty_does_not_touch_existing_data(project):
    from django.core.management import call_command

    before = Task.objects.count()
    call_command("seed_demo", if_empty=True, stdout=open("/dev/null", "w"))
    assert Task.objects.count() == before


def test_superuser_is_application_admin(db):
    from apps.accounts.models import User

    u = User.objects.create_superuser(username="root", password="x-Test-Passw0rd")
    assert u.role == User.Role.ADMIN


def test_task_progress_can_be_limited_to_one_project(admin, boss, project, make_project, client_for):
    other = make_project(boss, name="Autre projet")
    Task.objects.create(project=other, title="T", due_date=date(2026, 11, 1))
    full = client_for(admin).get("/api/v1/dashboard/").json()
    only = client_for(admin).get(f"/api/v1/dashboard/?tasks_project={other.id}").json()
    assert only["task_progress"]["total"] == 1
    assert full["task_progress"]["total"] > 1
    # Les indicateurs du haut de page ne dépendent pas de ce filtre.
    assert only["kpis"] == full["kpis"]


def test_week_lists_meetings_and_deadlines_with_people(admin, boss, worker, project, make_task, client_for):
    from datetime import datetime, time

    from django.utils import timezone

    from apps.projects.models import CalendarEvent, Milestone

    at = timezone.make_aware(datetime.combine(date(2026, 10, 15), time(10, 0)))
    meeting = CalendarEvent.objects.create(title="Réunion", starts_at=at)
    meeting.participants.set([boss, worker])
    Milestone.objects.create(project=project, name="Jalon passé", due_date=date(2026, 10, 13))
    make_task(project, date(2026, 10, 16), assignee=worker, title="Tâche à rendre")

    days = client_for(admin).get("/api/v1/dashboard/").json()["week"]["days"]
    items = {i["title"]: i for d in days for i in d["items"]}
    assert [p["name"] for p in items["Réunion"]["people"]] == ["boss", "worker"]
    assert items["Jalon passé"]["late"] is True
    assert items["Jalon passé"]["people"][0]["name"] == "boss"
    assert items["Tâche à rendre"]["people"] == [{"initials": "W", "name": "worker"}]


def test_trend_for_all_projects_ignores_completed_ones(admin, boss, make_project, client_for):
    from apps.projects.models import Milestone, Project

    done = make_project(boss, name="Projet achevé", status=Project.Status.COMPLETED)
    Milestone.objects.create(project=done, name="Jalon achevé", due_date=date(2026, 9, 10), achieved_on=date(2026, 9, 10))
    running = make_project(boss, name="Projet en cours")
    Milestone.objects.create(project=running, name="Jalon manqué", due_date=date(2026, 9, 20))

    def sept(data):
        return next(m for m in data["trend"] if m["month"] == "2026-09")

    everything = client_for(admin).get("/api/v1/dashboard/").json()
    assert (sept(everything)["total"], sept(everything)["pct"]) == (1, 0)
    only_done = client_for(admin).get(f"/api/v1/dashboard/?trend_project={done.id}").json()
    assert (sept(only_done)["total"], sept(only_done)["pct"]) == (1, 100)


def test_gantt_lists_key_dates(admin, project, client_for):
    from apps.projects.models import ProjectKeyDate

    ProjectKeyDate.objects.create(project=project, date=date(2026, 10, 22), label="Revue avec le partenaire")
    rows = client_for(admin).get("/api/v1/dashboard/").json()["gantt"]
    assert next(r for r in rows if r["id"] == project.id)["key_dates"] == [{"label": "Revue avec le partenaire", "date": "2026-10-22"}]


def test_gantt_lists_milestone_dependencies(admin, project, client_for):
    from apps.projects.models import Milestone

    a = Milestone.objects.create(project=project, name="Maquettes", due_date=date(2026, 10, 1))
    b = Milestone.objects.create(project=project, name="Version bêta", due_date=date(2026, 10, 30))
    b.depends_on.add(a)
    rows = client_for(admin).get("/api/v1/dashboard/").json()["gantt"]
    ms = {m["name"]: m for m in next(r for r in rows if r["id"] == project.id)["milestones"]}
    assert ms["Version bêta"]["depends_on"] == [a.id]
    assert ms["Maquettes"]["depends_on"] == []


def test_each_profile_gets_a_unique_avatar_and_can_change_it(admin, boss, worker, client_for):
    from apps.accounts.models import User

    avatars = list(User.objects.values_list("avatar", flat=True))
    assert all(avatars) and len(set(avatars)) == len(avatars)
    before = client_for(worker).get("/api/v1/auth/me/").json()["avatar"]
    after = client_for(worker).post("/api/v1/auth/me/avatar/", {"style": "feminine"}, format="json").json()
    assert after["avatar_style"] == "feminine" and after["avatar"] != before
    assert "beard=none" in after["avatar"]
    data = client_for(admin).get("/api/v1/dashboard/").json()
    assert data["avatars"]["worker"] == after["avatar"]


def test_dashboard_layout_is_saved_per_user_and_validated(worker, boss, client_for):
    client = client_for(worker)
    assert client.get("/api/v1/auth/me/").json()["dashboard_layout"] == {}
    saved = client.post("/api/v1/auth/me/layout/", {"main": ["tasks", "trend"], "side": ["week"]}, format="json").json()
    assert saved["dashboard_layout"] == {"main": ["tasks", "trend"], "side": ["week"]}
    # Propre à chaque personne
    assert client_for(boss).get("/api/v1/auth/me/").json()["dashboard_layout"] == {}
    # Identifiants de carte contrôlés
    assert client.post("/api/v1/auth/me/layout/", {"main": ["<script>"]}, format="json").status_code == 400
    # Listes vides : retour à la disposition par défaut
    assert client.post("/api/v1/auth/me/layout/", {}, format="json").json()["dashboard_layout"] == {}


def test_projects_list_and_detail_respect_scope(admin, boss, worker, stranger, project, make_project, client_for):
    hidden = make_project(boss, name="Projet sans worker")
    listed = client_for(admin).get("/api/v1/projects/").json()["projects"]
    assert listed and {"id", "name", "health", "team"} <= set(listed[0])
    pid = listed[0]["id"]
    detail = client_for(admin).get(f"/api/v1/projects/{pid}/").json()
    assert detail["project"]["id"] == pid and detail["can_manage"] is True
    assert {"tasks", "milestones", "activities", "deliverables", "team", "log"} <= set(detail)
    # Hors périmètre : un membre ne voit que les projets où il a une tâche
    assert [p["id"] for p in client_for(worker).get("/api/v1/projects/").json()["projects"]] == [project.id]
    assert client_for(worker).get(f"/api/v1/projects/{hidden.id}/").status_code == 404
    assert client_for(stranger).get(f"/api/v1/projects/{project.id}/").status_code == 404
    # Le membre peut changer le statut de sa propre tâche
    assert client_for(worker).get(f"/api/v1/projects/{project.id}/").json()["tasks"][0]["can_edit"] is True
    assert client_for(admin).get("/api/v1/projects/?status=completed").status_code == 200
    assert client_for(admin).get("/api/v1/projects/?status=bad").status_code == 400


def test_my_tasks_mine_and_managed_projects(boss, worker, project, client_for):
    mine = client_for(worker).get("/api/v1/my-tasks/").json()
    assert mine["scope"] == "mine" and [t["title"] for t in mine["tasks"]] == ["Tâche de worker"]
    assert mine["tasks"][0]["can_edit"] is True and mine["tasks"][0]["can_approve"] is False
    # Un membre ne peut pas voir les tâches « de ses projets »
    assert client_for(worker).get("/api/v1/my-tasks/?scope=projects").json()["scope"] == "mine"
    managed = client_for(boss).get("/api/v1/my-tasks/?scope=projects").json()
    assert managed["scope"] == "projects" and len(managed["tasks"]) == 1 and managed["tasks"][0]["can_approve"] is True
    assert client_for(boss).get("/api/v1/my-tasks/").json()["tasks"] == []


def test_calendar_month_grid(worker, project, client_for):
    data = client_for(worker).get("/api/v1/calendar/?year=2026&month=10").json()
    assert data["month"] == 10 and len(data["days"]) % 7 == 0
    assert data["days"][0]["date"] <= "2026-10-01" <= data["days"][6]["date"]
    items = [i for d in data["days"] for i in d["items"]]
    assert any(i["kind"] == "task" and i["title"] == "Tâche de worker" for i in items)
    assert client_for(worker).get("/api/v1/calendar/?month=13").status_code == 400


def test_team_screen_lists_members_with_their_projects(admin, worker, project, client_for):
    data = client_for(admin).get("/api/v1/teams/").json()
    w = next(m for m in data["members"] if m["name"] == "worker")
    assert [p["name"] for p in w["projects"]] == ["Projet test"] and w["open_tasks"] == 1
    assert all(m["name"] != "admin" for m in data["members"])
    assert client_for(admin).get("/api/v1/teams/?country=ZZ").status_code == 400


def test_notifications_unread_and_reminders_for_me(boss, worker, project, client_for):
    task = project.tasks.first()
    client_for(boss).post(f"/api/v1/tasks/{task.id}/remind/")
    data = client_for(worker).get("/api/v1/notifications/").json()
    assert data["unread"] == 1 and data["feed"][0]["for_me"] is True
    assert {"total", "counts", "items"} <= set(data["to_handle"])
    after = client_for(worker).post("/api/v1/notifications/seen/").json()
    assert after["unread"] == 0 and not any(f["unread"] for f in after["feed"])


def test_report_json_and_csv_export(admin, project, client_for):
    data = client_for(admin).get("/api/v1/reports/?period=year").json()
    assert data["projects"][0]["name"] == "Projet test" and data["by_country"][0]["country"] == "Bénin"
    csv = client_for(admin).get("/api/v1/reports/?export=csv")
    assert csv.status_code == 200 and csv["Content-Type"].startswith("text/csv")
    text = csv.content.decode("utf-8")
    assert text.startswith("﻿Projet;Pays") and "Projet test;Bénin" in text


def test_administration_is_admin_only_and_manages_accounts(admin, boss, worker, country, client_for):
    from rest_framework.test import APIClient

    assert client_for(boss).get("/api/v1/admin/overview/").status_code == 403
    assert client_for(worker).post("/api/v1/admin/users/", {"username": "x"}, format="json").status_code == 403
    c = client_for(admin)
    created = c.post("/api/v1/admin/users/", {"username": "nouvelle", "first_name": "Ama", "role": "responsable", "country": "BJ"}, format="json")
    assert created.status_code == 201
    password = created.json()["password"]
    fresh = APIClient()
    assert fresh.post("/api/v1/auth/login/", {"username": "nouvelle", "password": password}, format="json").status_code == 200
    assert c.post("/api/v1/admin/users/", {"username": "Nouvelle"}, format="json").status_code == 400  # déjà pris
    # Pas de suppression de ses propres droits
    assert c.patch(f"/api/v1/admin/users/{admin.id}/", {"role": "membre"}, format="json").status_code == 400
    assert c.patch(f"/api/v1/admin/users/{worker.id}/", {"is_active": False}, format="json").status_code == 200
    # Projet : dates et responsable contrôlés
    bad = c.post("/api/v1/admin/projects/", {"name": "P", "country": "BJ", "owner": boss.id, "start_date": "2026-11-01", "end_date": "2026-10-01"}, format="json")
    assert bad.status_code == 400
    ok = c.post("/api/v1/admin/projects/", {"name": "P", "country": "BJ", "owner": boss.id, "start_date": "2026-10-01", "end_date": "2026-12-01"}, format="json")
    assert ok.status_code == 201
    pid = ok.json()["project"]["id"]
    assert c.patch(f"/api/v1/admin/projects/{pid}/", {"status": "completed"}, format="json").status_code == 200
    assert c.post("/api/v1/admin/countries/", {"code": "ml", "name": "Mali"}, format="json").status_code == 201
    assert c.post("/api/v1/admin/countries/", {"code": "ML", "name": "Mali"}, format="json").status_code == 400


def test_milestone_and_deliverable_entry(boss, other_boss, worker, project, client_for):
    c = client_for(boss)
    # Création, dates contrôlées
    assert c.post(f"/api/v1/projects/{project.id}/milestones/", {"name": "Hors projet", "due_date": "2027-01-10"}, format="json").status_code == 400
    a = c.post(f"/api/v1/projects/{project.id}/milestones/", {"name": "Cadrage", "due_date": "2026-09-20"}, format="json").json()["id"]
    b = c.post(f"/api/v1/projects/{project.id}/milestones/", {"name": "Livraison", "due_date": "2026-11-20", "depends_on": [a]}, format="json").json()["id"]
    # Pas de boucle de dépendances
    assert c.patch(f"/api/v1/milestones/{a}/", {"depends_on": [b]}, format="json").status_code == 400
    assert c.patch(f"/api/v1/milestones/{a}/", {"achieved_on": "2026-09-19"}, format="json").status_code == 200
    # Droits : ni un membre ni un autre responsable
    assert client_for(worker).patch(f"/api/v1/milestones/{a}/", {"name": "x"}, format="json").status_code == 403
    assert client_for(other_boss).delete(f"/api/v1/milestones/{a}/").status_code == 404
    # Livrables
    d = c.post(f"/api/v1/projects/{project.id}/deliverables/", {"name": "Rapport", "due_date": "2026-11-15"}, format="json").json()["id"]
    assert c.patch(f"/api/v1/deliverables/{d}/", {"delivered_on": "2026-10-14"}, format="json").status_code == 200
    detail = c.get(f"/api/v1/projects/{project.id}/").json()
    assert [x["name"] for x in detail["milestones"]] == ["Cadrage", "Livraison"] and detail["milestones"][1]["depends_on"] == [a]
    assert detail["deliverables"][0]["delivered_on"] == "2026-10-14"
    assert c.delete(f"/api/v1/deliverables/{d}/").status_code == 204
    assert c.delete(f"/api/v1/milestones/{b}/").status_code == 204


def test_task_activity_and_key_date_entry(boss, worker, stranger, project, client_for):
    c = client_for(boss)
    act = c.post(f"/api/v1/projects/{project.id}/activities/", {"name": "Terrain", "start_date": "2026-10-01", "end_date": "2026-10-20"}, format="json")
    assert act.status_code == 201
    aid = act.json()["id"]
    assert c.post(f"/api/v1/projects/{project.id}/activities/", {"name": "X", "start_date": "2026-10-20", "end_date": "2026-10-01"}, format="json").status_code == 400
    t = c.post(f"/api/v1/projects/{project.id}/tasks/", {"title": "Saisir", "due_date": "2026-10-18", "activity": aid, "assignee": worker.id, "priority": "h"}, format="json")
    assert t.status_code == 201
    tid = t.json()["id"]
    assert c.patch(f"/api/v1/tasks/{tid}/", {"due_date": "2026-10-19", "assignee": stranger.id}, format="json").status_code == 200
    assert client_for(worker).patch(f"/api/v1/tasks/{tid}/", {"title": "x"}, format="json").status_code in (403, 404)
    k = c.post(f"/api/v1/projects/{project.id}/key-dates/", {"label": "Revue", "date": "2026-10-25"}, format="json").json()["id"]
    detail = c.get(f"/api/v1/projects/{project.id}/").json()
    task = next(x for x in detail["tasks"] if x["id"] == tid)
    assert task["assignee_id"] == stranger.id and task["activity_id"] == aid and task["priority"] == "h"
    assert detail["key_dates"][0]["id"] == k and detail["people"]
    assert c.delete(f"/api/v1/tasks/{tid}/").status_code == 204
    assert c.delete(f"/api/v1/activities/{aid}/").status_code == 204
    assert c.delete(f"/api/v1/key-dates/{k}/").status_code == 204


def test_meetings_entry(boss, worker, project, client_for):
    c = client_for(boss)
    e = c.post("/api/v1/events/", {"title": "Point d'étape", "date": "2026-10-16", "time": "10:30", "project": project.id, "participants": [worker.id]}, format="json")
    assert e.status_code == 201
    eid = e.json()["id"]
    assert client_for(worker).post("/api/v1/events/", {"title": "x", "date": "2026-10-16"}, format="json").status_code == 403
    assert client_for(worker).delete(f"/api/v1/events/{eid}/").status_code == 403
    cal = client_for(worker).get("/api/v1/calendar/?year=2026&month=10").json()
    ev = next(i for d in cal["days"] for i in d["items"] if i.get("event_id") == eid)
    assert ev["time"] == "10:30" and ev["participant_ids"] == [worker.id]
    assert c.patch(f"/api/v1/events/{eid}/", {"time": "14:00"}, format="json").status_code == 200
    assert c.delete(f"/api/v1/events/{eid}/").status_code == 204


def test_search_respects_scope(boss, worker, stranger, project, make_project, client_for):
    make_project(boss, name="Projet caché")
    r = client_for(worker).get("/api/v1/search/?q=projet").json()
    assert [p["name"] for p in r["projects"]] == ["Projet test"]
    assert client_for(worker).get("/api/v1/search/?q=worker").json()["tasks"][0]["title"] == "Tâche de worker"
    assert client_for(stranger).get("/api/v1/search/?q=worker").json()["tasks"] == []
    assert client_for(boss).get("/api/v1/search/?q=w").json()["projects"] == []
