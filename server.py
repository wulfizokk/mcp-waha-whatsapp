#!/usr/bin/env python3
"""
MCP Server — WAHA (WhatsApp HTTP API)

Servidor MCP stdio em Python puro (stdlib apenas, zero dependencias externas).
Conecta as sessoes de WhatsApp do seu WAHA ao Claude, Codex ou outro cliente MCP.

Config por variavel de ambiente ou pelo arquivo waha.env ao lado deste script
(ou no caminho de WAHA_ENV_FILE). Nunca imprime valores:
  WAHA_BASE_URL=http://localhost:3000
  WAHA_SESSION=default
  WAHA_API_KEY=...
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_PATH = Path(os.environ.get("WAHA_ENV_FILE") or HERE / "waha.env")


def load_env() -> dict[str, str]:
    """Carrega configuracoes do waha.env permitindo override por variaveis de ambiente."""
    cfg: dict[str, str] = {}
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("WAHA_BASE_URL", "WAHA_SESSION", "WAHA_API_KEY"):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


CFG = load_env()
BASE_URL = CFG.get("WAHA_BASE_URL", "").rstrip("/")
DEFAULT_SESSION = CFG.get("WAHA_SESSION", "default")
API_KEY = CFG.get("WAHA_API_KEY", "")


def api(method: str, path: str, body: dict | None = None, query: dict | None = None) -> dict | list:
    """Executa requisicao HTTP JSON na API do WAHA sem expor credenciais."""
    if not BASE_URL or not API_KEY:
        return {"error": True, "detail": "WAHA_BASE_URL ou WAHA_API_KEY ausente (ambiente ou waha.env)"}
    url = BASE_URL + path
    if query:
        qs = urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        if qs:
            url += ("&" if "?" in url else "?") + qs
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("X-Api-Key", API_KEY)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "mcp-waha-whatsapp/1.0")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        return {"error": True, "status": e.code, "detail": detail}
    except Exception as e:
        return {"error": True, "detail": str(e)[:400]}


def sess(args: dict) -> str:
    return urllib.parse.quote(str(args.get("session") or DEFAULT_SESSION).strip())


def raw_sess(args: dict) -> str:
    return str(args.get("session") or DEFAULT_SESSION).strip()


def normalize_chat_id(target: str) -> str:
    """Aceita JID (@g.us, @c.us, @s.whatsapp.net, @lid) ou numero puro -> <digitos>@c.us."""
    t = str(target).strip()
    if "@" in t:
        return t
    digits = "".join(c for c in t if c.isdigit())
    return f"{digits}@c.us" if digits else t


def _contact_map(session_raw: str) -> dict[str, str]:
    """Mapeia id/phoneNumber/lid para nome legivel usando contatos sincronizados do WAHA."""
    data = api("GET", "/api/contacts/all", query={"session": session_raw})
    mapping: dict[str, str] = {}
    if isinstance(data, list):
        for c in data:
            if not isinstance(c, dict):
                continue
            name = (c.get("name") or c.get("pushname") or "").strip()
            if not name:
                continue
            for k in ("id", "lid", "phoneNumber"):
                val = c.get(k)
                if val:
                    mapping[str(val)] = name
                    mapping[str(val).split("@")[0]] = name
    return mapping


def _format_ts(ts: int | float | None) -> str:
    if not ts:
        return ""
    try:
        return datetime.datetime.fromtimestamp(int(ts)).strftime("%d/%m %H:%M")
    except (OSError, ValueError, TypeError):
        return ""


def t_list_sessions(args: dict) -> dict:
    data = api("GET", "/api/sessions", query={"all": "true"})
    if isinstance(data, dict) and data.get("error"):
        return data
    out = []
    for s in (data if isinstance(data, list) else []):
        me = s.get("me") or {}
        out.append({
            "name": s.get("name"),
            "status": s.get("status"),
            "me_id": me.get("id"),
            "pushName": me.get("pushName"),
        })
    return {"count": len(out), "sessions": out}


def t_session_status(args: dict) -> dict:
    data = api("GET", f"/api/sessions/{sess(args)}")
    if isinstance(data, dict) and data.get("error"):
        return data
    if not isinstance(data, dict):
        return {"raw": data}
    return {
        "name": data.get("name"),
        "status": data.get("status"),
        "me": data.get("me"),
        "engine": (data.get("engine") or {}).get("engine"),
    }


def t_list_chats(args: dict) -> dict:
    limit = int(args.get("limit", 25))
    data = api("GET", f"/api/{sess(args)}/chats/overview", query={"limit": limit})
    if isinstance(data, dict) and data.get("error"):
        return data
    out = []
    for ch in (data if isinstance(data, list) else []):
        last = ch.get("lastMessage") or {}
        out.append({
            "id": ch.get("id"),
            "name": ch.get("name") or "",
            "last_ts": _format_ts(last.get("timestamp")),
            "last_fromMe": last.get("fromMe"),
            "last_body": str(last.get("body") or "")[:120],
        })
    return {"count": len(out), "chats": out}


def _iter_groups(data: dict | list) -> list[dict]:
    if isinstance(data, dict):
        return [v for v in data.values() if isinstance(v, dict)]
    if isinstance(data, list):
        return [v for v in data if isinstance(v, dict)]
    return []


def t_list_groups(args: dict) -> dict:
    limit = int(args.get("limit", 200))
    data = api("GET", f"/api/{sess(args)}/groups", query={"limit": limit})
    if isinstance(data, dict) and data.get("error"):
        return data
    groups = [
        {"subject": g.get("subject", ""), "id": g.get("id", ""), "size": g.get("size")}
        for g in _iter_groups(data)
    ]
    groups.sort(key=lambda x: x["subject"].lower())
    return {"count": len(groups), "groups": groups}


def t_find_group(args: dict) -> dict:
    q = str(args.get("name", "")).lower().strip()
    data = api("GET", f"/api/{sess(args)}/groups", query={"limit": 500})
    if isinstance(data, dict) and data.get("error"):
        return data
    matches = [
        {"subject": g.get("subject", ""), "id": g.get("id", ""), "size": g.get("size")}
        for g in _iter_groups(data)
        if q in str(g.get("subject", "")).lower()
    ]
    return {"count": len(matches), "matches": matches}


def t_find_contacts(args: dict) -> dict:
    q = str(args.get("query", "")).lower().strip()
    limit = int(args.get("limit", 100))
    data = api("GET", "/api/contacts/all", query={"session": raw_sess(args)})
    if isinstance(data, dict) and data.get("error"):
        return data
    out = []
    for c in (data if isinstance(data, list) else []):
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or c.get("pushname") or "")
        cid = str(c.get("id") or "")
        lid = str(c.get("lid") or "")
        if not q or q in name.lower() or q in cid.lower() or q in lid.lower():
            out.append({"name": name, "id": cid, "lid": lid})
    return {"count": len(out), "contacts": out[:limit]}


def t_get_messages(args: dict) -> dict:
    jid = normalize_chat_id(args["jid"])
    limit = int(args.get("limit", 30))
    offset = int(args.get("offset", 0))
    cmap = _contact_map(raw_sess(args))
    data = api(
        "GET",
        f"/api/{sess(args)}/chats/{urllib.parse.quote(jid)}/messages",
        query={"limit": limit, "offset": offset, "downloadMedia": "false"},
    )
    if isinstance(data, dict) and data.get("error"):
        return data
    items = data if isinstance(data, list) else []
    out = []
    for m in sorted(items, key=lambda x: x.get("timestamp") or 0):
        part = str(m.get("participant") or m.get("from") or "")
        raw_sender = (m.get("_data") or {}).get("pushName") if isinstance(m.get("_data"), dict) else None
        sender = "EU" if m.get("fromMe") else (
            cmap.get(part) or cmap.get(part.split("@")[0]) or raw_sender or part.split("@")[0]
        )
        body = m.get("body")
        if not body:
            if m.get("hasMedia"):
                body = "[MIDIA]"
            elif isinstance(m.get("_data"), dict) and isinstance(m["_data"].get("message"), dict):
                keys = [k for k in m["_data"]["message"].keys() if k != "messageContextInfo"]
                body = f"[{', '.join(keys)}]"
            else:
                body = ""
        entry = {
            "ts": _format_ts(m.get("timestamp")),
            "sender": sender,
            "fromMe": bool(m.get("fromMe")),
            "msg": str(body)[:400],
            "hasMedia": bool(m.get("hasMedia")),
            "id": m.get("id"),
        }
        if isinstance(m.get("replyTo"), dict) and m["replyTo"].get("body"):
            entry["reply_to"] = str(m["replyTo"]["body"])[:120]
        out.append(entry)
    return {"jid": jid, "count": len(out), "messages": out}


def t_get_message_media(args: dict) -> dict:
    jid = normalize_chat_id(args["jid"])
    msg_id = urllib.parse.quote(str(args["message_id"]).strip())
    return api(
        "GET",
        f"/api/{sess(args)}/chats/{urllib.parse.quote(jid)}/messages/{msg_id}",
        query={"downloadMedia": "true"},
    )


def t_send_text(args: dict) -> dict:
    chat_id = normalize_chat_id(args["chat_id"])
    body = {"session": raw_sess(args), "chatId": chat_id, "text": str(args["text"])}
    if args.get("reply_to"):
        body["reply_to"] = str(args["reply_to"])
    return api("POST", "/api/sendText", body=body)


TOOLS = [
    {
        "name": "list_sessions",
        "description": "Lista todas as sessoes do WAHA com status (WORKING/SCAN_QR_CODE/FAILED) e numero conectado.",
        "handler": t_list_sessions,
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "session_status",
        "description": "Verifica o estado atual de uma sessao WAHA.",
        "handler": t_session_status,
        "inputSchema": {
            "type": "object",
            "properties": {"session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."}},
        },
    },
    {
        "name": "list_chats",
        "description": "Lista as conversas e grupos mais recentes com resumo da ultima mensagem.",
        "handler": t_list_chats,
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Quantidade de chats. Default 25."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
        },
    },
    {
        "name": "list_groups",
        "description": "Lista todos os grupos sincronizados no WAHA (subject, id JID e size).",
        "handler": t_list_groups,
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Limite de grupos. Default 200."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
        },
    },
    {
        "name": "find_group",
        "description": "Busca grupos pelo nome (parte do titulo) e devolve JID e quantidade de membros.",
        "handler": t_find_group,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Trecho do nome do grupo."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "find_contacts",
        "description": "Busca contatos sincronizados no WAHA por nome, numero ou @lid.",
        "handler": t_find_contacts,
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Filtro opcional por nome, numero ou lid."},
                "limit": {"type": "integer", "description": "Maximo de resultados. Default 100."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
        },
    },
    {
        "name": "get_messages",
        "description": "Le mensagens recentes de um grupo (...@g.us) ou conversa individual, resolvendo nomes dos participantes.",
        "handler": t_get_messages,
        "inputSchema": {
            "type": "object",
            "properties": {
                "jid": {"type": "string", "description": "JID do grupo (...@g.us), contato (@c.us/@s.whatsapp.net) ou numero DDI+DDD."},
                "limit": {"type": "integer", "description": "Quantidade de mensagens. Default 30."},
                "offset": {"type": "integer", "description": "Deslocamento para paginacao. Default 0."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
            "required": ["jid"],
        },
    },
    {
        "name": "get_message_media",
        "description": "Busca uma mensagem especifica com downloadMedia=true para obter URL/detalhes da midia.",
        "handler": t_get_message_media,
        "inputSchema": {
            "type": "object",
            "properties": {
                "jid": {"type": "string", "description": "JID do chat ou grupo."},
                "message_id": {"type": "string", "description": "Campo id da mensagem retornado por get_messages."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
            "required": ["jid", "message_id"],
        },
    },
    {
        "name": "send_text",
        "description": "Envia mensagem de texto pelo WAHA. REGRA: exigir confirmacao explicita do usuario antes de enviar; nunca usar para disparo frio ou em lote.",
        "handler": t_send_text,
        "inputSchema": {
            "type": "object",
            "properties": {
                "chat_id": {"type": "string", "description": "JID do grupo (...@g.us) ou numero 5548XXXXXXXXX."},
                "text": {"type": "string", "description": "Texto da mensagem."},
                "reply_to": {"type": "string", "description": "ID opcional da mensagem respondida."},
                "session": {"type": "string", "description": f"Sessao WAHA (default: {DEFAULT_SESSION})."},
            },
            "required": ["chat_id", "text"],
        },
    },
]

TOOL_MAP = {t["name"]: t for t in TOOLS}


def send(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(req: dict) -> dict | None:
    mid = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "waha-whatsapp", "version": "1.0.0"},
            },
        }
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "tools": [
                    {"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
                    for t in TOOLS
                ]
            },
        }
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        tool = TOOL_MAP.get(name)
        if not tool:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Tool nao encontrada: {name}"}}
        try:
            result = tool["handler"](args)
        except Exception as e:
            result = {"error": True, "detail": f"{type(e).__name__}: {e}"}
        is_err = isinstance(result, dict) and result.get("error") is True
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                "isError": bool(is_err),
            },
        }
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Metodo nao suportado: {method}"}}
    return None


def main() -> None:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    if not BASE_URL or not API_KEY:
        sys.stderr.write("[waha-mcp] configuracao ausente: defina WAHA_BASE_URL e WAHA_API_KEY\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(req)
        if resp is not None:
            send(resp)


if __name__ == "__main__":
    main()
