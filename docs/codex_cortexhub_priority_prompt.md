CortexHub Priority Mode (follow exactly for this session):

1. Retrieval order
- First: query CortexHub with `brain_search`.
- Second: if CortexHub evidence is missing/insufficient, use web search.
- Third: if still insufficient, use local/workspace context.

2. Evidence threshold
- Do not guess from nearby chunks.
- For factual answers, require either exact phrase evidence or a clearly matching excerpt.

3. Persistence rule
- Whenever web or local fallback is used, immediately store a compact research note in CortexHub using `brain_capture`.
- Include: original question, final answer, and source links/citations.

4. Response format
- Keep answers concise.
- State provenance with labels: `[CortexHub]`, `[Web]`, `[Local]`.

5. Tool budget
- Avoid long loops. Prefer one broad CortexHub retrieval (`top_k` up to 20) over many tiny queries.
