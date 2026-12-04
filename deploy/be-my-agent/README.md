# CHIRON v0.3.3 on Be My Agent

The root Dockerfile installs the original v0.3.3 release wheel and verifies its SHA-256. Use Git source build from this branch with Dockerfile path `Dockerfile` and container port 8000. Streamable HTTP runs at `/mcp`, with readiness at `/readyz`.

The frozen contest database contains five labelled synthetic notices and two independently checked official notices from the Korean Scholarship Foundation. The official records are a dated snapshot, and eligibility summaries describe the announced scope without deciding individual eligibility. The snapshot contains no original full notice text or attachments.

The contest adapter projects each tool result onto vetted titles and exact source URLs, date fields, and limited status metadata. Its text and structured MCP results are generated from that same projection. Raw excerpts, arbitrary source strings, and detailed historical payloads stay outside the tool response. The evidence tool takes one opportunity ID. The only exposed operations are the seven public read-only tools.

## Official snapshot

- [2027 spring student aid, first application round](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21508)
- [2027 spring campus work-study, first application round](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21507)

Both list a student application deadline of 2027-01-07 18:00 KST, and a separate deadline for documents and household consent of 2027-01-14 18:00 KST.

[Builder MCP documentation](https://docs.be-myagent.ai/provider-guide/flow/editor/mcp)
