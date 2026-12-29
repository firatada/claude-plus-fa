# Tools reference (excerpt saved 2026-12-17 from https://code.claude.com/docs/en/tools-reference.md)

* **Jupyter notebooks**: `.ipynb` files return all cells with their outputs, including code, markdown, and visualizations. A notebook whose cells come to more than 256 KB, or more than the [token limit](#large-files), returns an error instead. On v2.1.346 or later, Claude can then read a range of its cells with `offset` and `limit`. Read refuses a notebook file over 100 MB.

### Large files

One Read call returns up to a token limit. To change the limit, set the [`CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS`](https://code.claude.com/docs/en/env-vars) variable. Claude reads a larger text file in pages with the `offset` and `limit` parameters.

On Claude Code v2.1.296 or later, Claude can instead set `allow_large: true` to read the whole file, or a long line range, in one call. It does this when it needs to, for example because you asked for the entire file. That read is sized against the room left in the session's [context window](https://code.claude.com/docs/en/context-window.md) instead of the default limits. Images, PDFs, and notebooks keep their limits.

What Claude receives when a read goes over the default limits:

* **Whole file over the token limit**: the first page of the file, with a `PARTIAL view` notice saying how much of the file it received and how to read more with `offset` and `limit`
* **Whole file over 256 KB, or an `offset` or `limit` read over the token limit**: an error telling it to read a portion with `offset` and `limit`, or to search for specific content with [Grep](#grep-tool-behavior) instead
