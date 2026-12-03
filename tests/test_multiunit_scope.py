from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from backend.multiunit_scope import resolve_unit, select_owner_unit

def test_user_cannot_choose_unit():
    db = MagicMock()
    request = SimpleNamespace(session={})
    user = SimpleNamespace(id=2, role="usuario", username="123")
    with pytest.raises(HTTPException) as exc:
        select_owner_unit(db, request, user, "owner", 9)
    assert exc.value.status_code == 403
    db.execute.assert_not_called()

def test_user_ignores_selected_unit_in_session():
    db = MagicMock()
    db.execute.return_value.mappings.return_value.one_or_none.return_value = {"id": 2, "name": "B"}
    request = SimpleNamespace(session={"selected_unit_id": 9})
    user = SimpleNamespace(id=4, role="usuario", username="123")
    assert resolve_unit(db, request, user, "owner")["id"] == 2
    assert db.execute.call_args.args[1] == {"id": 4}

def test_user_without_active_unit_denied():
    db = MagicMock()
    db.execute.return_value.mappings.return_value.one_or_none.return_value = None
    with pytest.raises(HTTPException) as exc:
        resolve_unit(db, SimpleNamespace(session={}), SimpleNamespace(id=4, role="usuario", username="123"), "owner")
    assert exc.value.status_code == 403

def test_owner_requires_selection():
    with pytest.raises(HTTPException) as exc:
        resolve_unit(MagicMock(), SimpleNamespace(session={}), SimpleNamespace(role="admin", username="owner"), "owner")
    assert exc.value.status_code == 409

def test_owner_can_select_active_unit():
    db = MagicMock()
    db.execute.return_value.mappings.return_value.one_or_none.return_value = {"id": 3, "name": "C"}
    request = SimpleNamespace(session={})
    user = SimpleNamespace(role="admin", username="owner")
    assert select_owner_unit(db, request, user, "owner", 3)["id"] == 3
    assert request.session["selected_unit_id"] == 3
