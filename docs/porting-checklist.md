# Is your project ready to publish?

Check these before you write `agent.yaml`. The `publish-to-aws` skill automates the first pass.

- [ ] **No dev server.** A runtime exposes only its invocation endpoint. Publish a static build to an outputs folder.
- [ ] **No absolute local paths.** Use paths relative to the project, and `OUTPUTS_DIR` for results.
- [ ] **No secrets in files.** Credentials come from the person's token or the execution role, never from the folder.
- [ ] **MCP servers are reachable.** A local-only (stdio) server needs a remote equivalent behind an AgentCore Gateway.
- [ ] **Model files are read-only.** The agent writes only its own source folder; checks enforce the rest.
- [ ] **A check that fails loudly.** The check runs at image build and again before each publish.
- [ ] **Data is scoped by the caller.** Tools take the organization from the token, never from the request.
- [ ] **Answer-only profile uses tools, not wording.** List only read tools; deny write and run tools.
- [ ] **No external web access needed.** Managed Agents does not offer `web_fetch` or `web_search` in preview.
