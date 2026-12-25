# mcp-waha-whatsapp

Servidor **MCP** que liga o Claude Code, o Codex ou outro cliente MCP ao **WhatsApp**, usando o seu [WAHA](https://waha.devlike.pro/).

*English: a dependency-free MCP server (Python standard library only) that lets AI agents read and answer WhatsApp chats through your own WAHA instance.*

É um arquivo Python só, sem dependência para instalar.

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `list_sessions`, `session_status` | mostra as sessões do WAHA e se estão conectadas |
| `list_chats` | conversas recentes, com um resumo da última mensagem |
| `list_groups`, `find_group` | lista os grupos ou busca pelo nome |
| `find_contacts` | busca contato por nome ou número |
| `get_messages` | lê a conversa em ordem, já com o nome de quem falou |
| `get_message_media` | busca os dados da mídia de uma mensagem |
| `send_text` | envia texto, com opção de responder citando |

Não há envio em lote, e isso é de propósito.

## Configurar

Você precisa de um WAHA no ar e de Python 3.10+. Defina as variáveis de ambiente ou crie um arquivo `waha.env` ao lado do `server.py`:

```ini
WAHA_BASE_URL=http://localhost:3000
WAHA_SESSION=default
WAHA_API_KEY=sua-chave
```

O `.gitignore` já ignora arquivos `.env`. Para guardar em outro lugar, aponte `WAHA_ENV_FILE` para o caminho.

No Claude Code:

```bash
claude mcp add waha -- python -X utf8 /caminho/para/server.py
```

## Antes de usar

- **Quem confirma o envio é o seu cliente MCP.** A descrição de `send_text` pede confirmação, mas isso é só uma instrução para o modelo. Deixe essa ferramenta sempre com aprovação manual.
- **Mensagem recebida é texto de terceiros.** Alguém pode escrever uma ordem para a IA dentro da conversa. Não dê ao agente permissão para agir sozinho com base no que leu.
- O WAHA não é um produto oficial do WhatsApp. Uso abusivo pode bloquear o número.

## Testes

```bash
python -X utf8 -m unittest
```

Rodam contra um WAHA falso em `127.0.0.1`: não usam internet nem número de verdade.

## Licença

MIT.
