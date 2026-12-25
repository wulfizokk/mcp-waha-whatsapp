"""Testa o servidor MCP contra um WAHA falso em localhost (sem rede e sem WhatsApp de verdade)."""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RECEBIDO = []


class WahaFalso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responde(self, dado, status=200):
        corpo = json.dumps(dado).encode()
        self.send_response(status)
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        RECEBIDO.append(("GET", self.path, self.headers.get("X-Api-Key"), None))
        if self.path.startswith("/api/contacts/all"):
            self.responde([{"id": "5511900000001@c.us", "name": "Maria"}])
        elif "/messages" in self.path:
            self.responde([
                {"id": "2", "timestamp": 200, "fromMe": True, "body": "oi"},
                {"id": "1", "timestamp": 100, "from": "5511900000001@c.us", "body": "bom dia"},
            ])
        else:
            self.responde({"message": "not found"}, 404)

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        RECEBIDO.append(("POST", self.path, self.headers.get("X-Api-Key"), corpo))
        self.responde({"id": "enviada"})


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HTTPServer(("127.0.0.1", 0), WahaFalso)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def fala(self, *pedidos, chave="chave-de-teste"):
        RECEBIDO.clear()
        env = {**os.environ, "WAHA_BASE_URL": f"http://127.0.0.1:{self.http.server_port}",
               "WAHA_API_KEY": chave, "WAHA_SESSION": "default", "WAHA_ENV_FILE": str(AQUI / "nao-existe.env")}
        entrada = "\n".join(json.dumps({"jsonrpc": "2.0", "id": i, **p}) for i, p in enumerate(pedidos, 1))
        r = subprocess.run([sys.executable, "-X", "utf8", str(AQUI / "server.py")], input=entrada,
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
        return [json.loads(l)["result"] for l in r.stdout.splitlines()], r

    def chama(self, nome, args, **k):
        (res,), r = self.fala({"method": "tools/call", "params": {"name": nome, "arguments": args}}, **k)
        return json.loads(res["content"][0]["text"]), res["isError"], r

    def test_lista_ferramentas(self):
        (ini, lista), _ = self.fala({"method": "initialize"}, {"method": "tools/list"})
        self.assertEqual(ini["serverInfo"]["name"], "waha-whatsapp")
        self.assertEqual(len(lista["tools"]), 9)

    def test_mensagens_em_ordem_e_com_nome(self):
        dado, erro, _ = self.chama("get_messages", {"jid": "5511900000001"})
        self.assertFalse(erro)
        self.assertEqual([(m["sender"], m["msg"]) for m in dado["messages"]], [("Maria", "bom dia"), ("EU", "oi")])

    def test_envio_monta_destino_e_usa_a_chave(self):
        _, erro, _ = self.chama("send_text", {"chat_id": "+55 11 90000-0001", "text": "olá"})
        self.assertFalse(erro)
        self.assertEqual(RECEBIDO, [("POST", "/api/sendText", "chave-de-teste",
                                     {"session": "default", "chatId": "5511900000001@c.us", "text": "olá"})])

    def test_erro_http_vira_erro_mcp_sem_mostrar_a_chave(self):
        dado, erro, r = self.chama("session_status", {})
        self.assertTrue(erro)
        self.assertEqual(dado["status"], 404)
        self.assertNotIn("chave-de-teste", r.stdout + r.stderr)

    def test_sem_configuracao_nao_chama_a_rede(self):
        _, erro, _ = self.chama("list_groups", {}, chave="")
        self.assertTrue(erro)
        self.assertEqual(RECEBIDO, [])


if __name__ == "__main__":
    unittest.main()
