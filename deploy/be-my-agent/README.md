# CHIRON v0.3.3 on Be My Agent

This deployment packages the public MCP gateway from the v0.3.3 product tag
`e2150661f7e24d6f969bff772c66c4f1bf302d91`. The container prepares five frozen,
synthetic notices using the product's scholarship rehearsal fixture. The notice
titles and origins mark them as examples. Their `example.org` links are fixture
identifiers. The assistant should tell the reader they are not application pages.

## Builder settings

In **Resources → MCP Server → Create MCP Server**, choose **Git source build**.

| Field | Value |
| --- | --- |
| Git URL | `https://github.com/jhchoi0309/Project-CHIRON` |
| Branch or ref | The deployment branch containing this directory on top of the v0.3.3 product tag |
| Dockerfile path | `deploy/be-my-agent/Dockerfile` |
| Container port | `8000` |
| Managed MCP paths | `/mcp` and `/` |
| Readiness path | `/readyz` |

Build with the repository root as Docker context. The public source build needs no
Git credentials, environment variables, or secrets. The deployment does not read
the host's home directory or open a personal MCP route.

Keep the container port behind Be My Agent's managed HTTPS ingress. The in-container
proxy forwards the MCP transport to the original gateway on loopback, and neither
process logs MCP request data. Keep request volumes low during the review because
the gateway applies its existing request limits to the loopback proxy connection.

## Verification

After deploying the MCP server, check that the builder lists seven public tools.
Search `장학`, open the returned notice ID with `get_opportunity`, and retrieve its
field evidence with the same ID. Check that the agent labels the result as a
synthetic example and can say when a field is missing. Exercise that sequence in
the agent's Playground and on the final builder endpoint before submitting it.

The official v0.3.3 wheel passed offline installation and package checks on
macOS arm64. The release's stdio preflight and a Streamable HTTP ASGI test each
called all seven public tools against the five fixtures. The ASGI test checked
the frozen public database, denied access to the personal route, and rejected an
untrusted browser Origin. The managed Linux image and Builder ingress require
verification in Be My Agent.

[Builder MCP guide](https://docs.be-myagent.ai/provider-guide/flow/editor/mcp) |
[CHIRON v0.3.3 release](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.3)
