"""Unit tests for code block and snippet formatting helpers."""

import re


def format_code_snippet(code: str) -> str:
    code = code.strip()
    if "\n" in code:
        lines = [line.rstrip() for line in code.split("\n")]
        return "\n".join(lines)

    if ";" in code:
        code = re.sub(r";\s*", ";\n", code)
        return code.strip()

    code = re.sub(
        r"(?<=[)\]}\'\"\w])\s+(print\(|console\.log\(|return\b|def\b|class\b|if\b|for\b|while\b|import\b|from\b|let\b|const\b|var\b)",
        r"\n\1",
        code,
    )
    code = re.sub(r"(?<=[)\]}\'\"\w])\s+([a-zA-Z_]\w*\s*=[^=])", r"\n\1", code)
    code = re.sub(r"(?<=[)\]}\'\"\w])\s+([a-zA-Z_]\w*\.[a-zA-Z_]\w*\()", r"\n\1", code)

    lines = [line.strip() for line in code.split("\n") if line.strip()]
    return "\n".join(lines)


def format_question_code_blocks(text: str) -> str:
    pattern = r"```([a-zA-Z0-9_-]*)\s*([\s\S]*?)```"
    if re.search(pattern, text):
        def repl(m):
            lang = m.group(1) or ""
            snippet = m.group(2) or ""
            formatted = format_code_snippet(snippet)
            return f"\n```{lang}\n{formatted}\n```\n"

        text = re.sub(pattern, repl, text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    code_intro_pattern = r"(^(?:.*?(?:code snippet|code|snippet|following program|following script))[:?]\s*)(.+)$"
    m = re.match(code_intro_pattern, text, flags=re.IGNORECASE | re.DOTALL)
    if m:
        prefix = m.group(1).strip()
        body = m.group(2).strip()
        if re.search(r"[=();{}]", body) and not body.endswith("?"):
            formatted_body = format_code_snippet(body)
            return f"{prefix}\n\n```\n{formatted_body}\n```"

    return text


def test_format_code_snippet_splits_glued_statements() -> None:
    out = format_code_snippet("x = [1, 2, 3] y = x y.append(4) print(x)")
    assert out == "x = [1, 2, 3]\ny = x\ny.append(4)\nprint(x)"


def test_format_code_snippet_splits_semicolons() -> None:
    out = format_code_snippet("int x = 10; int y = 20; std::cout << x + y;")
    assert out.splitlines() == ["int x = 10;", "int y = 20;", "std::cout << x + y;"]


def test_format_question_code_blocks_fenced_and_unfenced() -> None:
    fenced = "Output? ```python x = [1, 2] y = x print(y) ```"
    formatted_fenced = format_question_code_blocks(fenced)
    assert "```python\nx = [1, 2]\ny = x\nprint(y)\n```" in formatted_fenced

    unfenced = "What is the output of the following code: x = [1, 2, 3] y = x y.append(4) print(x)"
    formatted_unfenced = format_question_code_blocks(unfenced)
    assert "```\nx = [1, 2, 3]\ny = x\ny.append(4)\nprint(x)\n```" in formatted_unfenced
