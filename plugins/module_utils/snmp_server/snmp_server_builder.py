"""Command and delta builders for TP-Link JetStream SNMP server settings."""

_VALID_SECURITY_MODELS = ("v1", "v2c", "v3")
_VALID_SECURITY_LEVELS = ("noAuthNoPriv", "authNoPriv", "authPriv")
_VALID_AUTH_PROTOCOLS = ("md5", "sha", "none")
_VALID_PRIV_PROTOCOLS = ("des", "aes", "none")

# The switch spells the attribute values differently from the module choices.
_AUTH_MODES = {"md5": "MD5", "sha": "SHA"}
_PRIV_MODES = {"des": "DES", "aes": "AES-128"}


def _quote(name):
    return f'"{name}"'


def validate_name(name, kind="name"):
    """Validate a group or user name against JetStream limits."""
    if not name:
        raise ValueError(f"SNMP {kind} name is required.")
    if len(name) > 16:
        raise ValueError(
            f"SNMP {kind} name '{name}' is too long; maximum is 16 characters."
        )
    if any(char.isspace() for char in name) or '"' in name:
        raise ValueError(
            f"SNMP {kind} name '{name}' must not contain spaces or quotes."
        )
    return name


def _normalize_version(version):
    text = str(version or "3").strip().lower()
    if text.startswith("v"):
        text = text[1:]
    return text


def _normalize_protocol(value, kind, choices):
    protocol = str(value or "none").strip().lower()
    if protocol not in choices:
        raise ValueError(
            f"Invalid SNMP {kind} '{value}'; expected one of {', '.join(choices)}."
        )
    return protocol


def _group_security(group):
    """Return the validated ``(security_model, security_level)`` of a group."""
    model = str(group.get("security_model") or "v3").lower()
    if model not in _VALID_SECURITY_MODELS:
        raise ValueError(
            f"Invalid SNMP group security_model '{model}'; "
            f"expected one of {', '.join(_VALID_SECURITY_MODELS)}."
        )
    level = group.get("security_level") or "authPriv"
    if level not in _VALID_SECURITY_LEVELS:
        raise ValueError(
            f"Invalid SNMP group security_level '{level}'; "
            f"expected one of {', '.join(_VALID_SECURITY_LEVELS)}."
        )
    return model, level


def resolve_user_group(user, groups=None, current_groups=None):
    """Return the group definition a user belongs to.

    A user cannot exist without its group, so the group must either be
    declared in ``groups`` or already be configured on the switch. Anything
    else is an error the playbook has to fix, not something to send to the
    switch and hope.
    """
    group_name = validate_name(user.get("group"), "group")
    for collection in (groups or [], current_groups or []):
        for group in collection:
            if group.get("name") == group_name:
                _group_security(group)
                return group
    raise ValueError(
        f"SNMP user '{user.get('name')}' references group '{group_name}', which "
        "is not declared in 'groups' and does not exist on the switch."
    )


def _group_views(group):
    return {
        "read_view": group.get("read_view") or None,
        "write_view": group.get("write_view") or None,
        "notify_view": group.get("notify_view") or None,
    }


def build_group_command(group):
    """Build the ``snmp-server group`` command for one desired group."""
    name = validate_name(group.get("name"), "group")
    security_model, security_level = _group_security(group)

    parts = [
        "snmp-server",
        "group",
        _quote(name),
        "smode",
        security_model,
        "slev",
        security_level,
    ]
    views = _group_views(group)
    if views["read_view"]:
        parts += ["read", views["read_view"]]
    if views["write_view"]:
        parts += ["write", views["write_view"]]
    if views["notify_view"]:
        parts += ["notify", views["notify_view"]]
    return " ".join(parts)


def build_group_delete_command(group):
    """Build the ``no snmp-server group`` command for an existing group."""
    name = validate_name(group.get("name"), "group")
    security_model, security_level = _group_security(group)
    return (
        f"no snmp-server group {_quote(name)} "
        f"smode {security_model} slev {security_level}"
    )


def _find_group(current_groups, name):
    for current in current_groups or []:
        if current.get("name") == name:
            return current
    return None


def _groups_match(current, desired):
    return (
        str(current.get("security_model") or "").lower()
        == str(desired.get("security_model") or "v3").lower()
        and str(current.get("security_level") or "").lower()
        == str(desired.get("security_level") or "").lower()
        and (current.get("read_view") or None) == desired.get("read_view")
        and (current.get("write_view") or None) == desired.get("write_view")
        and (current.get("notify_view") or None) == desired.get("notify_view")
    )


def build_group_delta(group, current_groups=None):
    """Return commands needed for one group, or None when already in sync."""
    name = validate_name(group.get("name"), "group")
    current = _find_group(current_groups, name)
    state = group.get("state", "present")

    if state == "absent":
        return [build_group_delete_command(current)] if current else None

    desired = {
        "name": name,
        "security_model": str(group.get("security_model") or "v3").lower(),
        "security_level": group.get("security_level") or "authPriv",
        **_group_views(group),
    }

    if current is None:
        return [build_group_command(group)]
    if _groups_match(current, desired):
        return None
    if (
        str(current.get("security_model") or "").lower() != desired["security_model"]
        or str(current.get("security_level") or "").lower()
        != str(desired["security_level"]).lower()
    ):
        # Security model and level are part of the group identifier, so the
        # existing entry must be removed before the new one can be created.
        return [build_group_delete_command(current), build_group_command(group)]
    return [build_group_command(group)]


def _user_protocols(user, security_level):
    """Return ``(auth_protocol, priv_protocol)`` checked against the group."""
    name = user.get("name")
    auth_protocol = _normalize_protocol(
        user.get("auth_protocol", "sha"), "auth_protocol", _VALID_AUTH_PROTOCOLS
    )
    priv_protocol = _normalize_protocol(
        user.get("priv_protocol", "des"), "priv_protocol", _VALID_PRIV_PROTOCOLS
    )

    if security_level == "noAuthNoPriv":
        if auth_protocol != "none" or priv_protocol != "none":
            raise ValueError(
                f"SNMP user '{name}': group security level is noAuthNoPriv, so "
                "auth_protocol and priv_protocol must be 'none'."
            )
    elif security_level == "authNoPriv":
        if auth_protocol == "none":
            raise ValueError(
                f"SNMP user '{name}': group security level is authNoPriv, so "
                "auth_protocol is required."
            )
        if priv_protocol != "none":
            raise ValueError(
                f"SNMP user '{name}': group security level is authNoPriv, so "
                "priv_protocol must be 'none'."
            )
    else:
        if auth_protocol == "none":
            raise ValueError(
                f"SNMP user '{name}': group security level is authPriv, so "
                "auth_protocol is required."
            )
        if priv_protocol == "none":
            raise ValueError(
                f"SNMP user '{name}': group security level is authPriv, so "
                "priv_protocol is required."
            )

    if auth_protocol != "none" and not user.get("auth_password"):
        raise ValueError(
            f"SNMP user '{name}': auth_password is required when "
            f"auth_protocol is '{auth_protocol}'."
        )
    if priv_protocol != "none" and not user.get("priv_password"):
        raise ValueError(
            f"SNMP user '{name}': priv_password is required when "
            f"priv_protocol is '{priv_protocol}'."
        )
    return auth_protocol, priv_protocol


def build_user_command(user, group):
    """Build the ``snmp-server user`` command for one desired user.

    The switch requires the ``local`` scope keyword after the name and spells
    every attribute as a keyword with its own value::

        snmp-server user NAME local GROUP smode v3 slev authPriv \
            cmode SHA cpwd .. emode DES epwd ..

    ``smode`` and ``slev`` are read from the group the user belongs to.
    """
    name = validate_name(user.get("name"), "user")
    group_name = validate_name(group.get("name"), "group")
    security_model, security_level = _group_security(group)
    auth_protocol, priv_protocol = _user_protocols(user, security_level)

    parts = [
        "snmp-server",
        "user",
        _quote(name),
        "local",
        _quote(group_name),
        "smode",
        security_model,
        "slev",
        security_level,
    ]
    if security_model != "v3":
        # shortcut: the v1/v2c cipher spelling is unverified on hardware;
        # such groups carry no auth/priv in practice. Check before relying on it.
        return " ".join(parts)

    if auth_protocol == "none":
        parts += ["cmode", "none"]
    else:
        parts += ["cmode", _AUTH_MODES[auth_protocol], "cpwd", user["auth_password"]]
    if priv_protocol == "none":
        parts += ["emode", "none"]
    else:
        parts += ["emode", _PRIV_MODES[priv_protocol], "epwd", user["priv_password"]]
    return " ".join(parts)


def redact_user_command(user, group):
    """Return the user command with both passwords replaced."""
    safe = dict(user)
    if safe.get("auth_password"):
        safe["auth_password"] = "<redacted>"
    if safe.get("priv_password"):
        safe["priv_password"] = "<redacted>"
    return build_user_command(safe, group)


def build_user_delete_command(user):
    """Build the ``no snmp-server user`` command for an existing user."""
    name = validate_name(user.get("name"), "user")
    return f"no snmp-server user {_quote(name)}"


def _find_user(current_users, name):
    for current in current_users or []:
        if current.get("name") == name:
            return current
    return None


def _users_match(current, user, group):
    security_model, security_level = _group_security(group)
    auth_protocol, priv_protocol = _user_protocols(user, security_level)
    current_level = str(current.get("security_level") or security_level).lower()
    return (
        current.get("group") == user.get("group")
        and _normalize_version(current.get("version")) == _normalize_version(security_model)
        and current_level == security_level.lower()
        and str(current.get("auth_protocol") or "none").lower() == auth_protocol
        and str(current.get("priv_protocol") or "none").lower() == priv_protocol
    )


def build_user_delta(
    user, current_users=None, groups=None, current_groups=None, update_password=None
):
    """Return commands needed for one user, or None when already in sync.

    The switch does not expose SNMPv3 passwords in ``show running-config``, so
    password changes cannot be detected. With ``update_password`` set to
    ``always`` the user command is re-sent on every run; the default
    ``on_create`` only creates users that are missing or structurally different.

    The user's group supplies ``smode``/``slev`` and must already exist, either
    in ``groups`` or on the switch; otherwise this raises ``ValueError``.
    """
    update_password = update_password or user.get("update_password", "on_create")
    name = validate_name(user.get("name"), "user")
    current = _find_user(current_users, name)
    state = user.get("state", "present")

    if state == "absent":
        if not current:
            return None
        command = build_user_delete_command(current)
        return [{"command": command, "redacted": command}]

    group = resolve_user_group(user, groups, current_groups)
    command = build_user_command(user, group)
    redacted = redact_user_command(user, group)

    if current is None:
        return [{"command": command, "redacted": redacted}]
    if update_password == "always":
        return [{"command": command, "redacted": redacted}]
    if _users_match(current, user, group):
        return None

    # Group, security level or protocol changes are applied by recreating the
    # user, because the switch treats them as part of the user's identity.
    return [
        {"command": build_user_delete_command(current), "redacted": build_user_delete_command(current)},
        {"command": command, "redacted": redacted},
    ]