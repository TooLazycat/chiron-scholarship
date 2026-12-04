# CHIRON v0.3.3 on Be My Agent

The root Dockerfile installs the original v0.3.3 release wheel. It verifies the wheel SHA-256 before installation and pins its runtime dependencies with the versioned distribution constraints. The branch combines the original v0.3.3 product with a small managed ingress and the original five synthetic scholarship rehearsal notices.

Use Git source build with this branch, Dockerfile path `Dockerfile`, and container port 8000. The managed ingress answers Streamable HTTP at `/mcp`, supports POST at the root, and serves readiness at `/readyz`. The server uses the public read-only tool set with a frozen database. Notice URLs under example.org are fixture identifiers. The deployed agent should identify these notices as examples.

Local validation installed the verified release wheel offline and used ASGI to exercise all seven advertised tools. It checked a same-ID search and evidence lookup, rejection of a private path and untrusted browser origin, and an unchanged public database. The managed Docker build and Builder connection are separate platform checks.
