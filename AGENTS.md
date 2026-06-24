# Repository Guidelines

## Project Structure & Module Organization
This repository is a small Python scraper project. The main implementation lives in `reddit_spider.py`, which fetches Reddit search results from the public JSON endpoint, filters posts, and writes an LLM-ready prompt file. The project notes are in `readme.md`. Runtime output is written as `reddit_pain_points_prompt.txt`; treat it as generated data, not source. There is currently no dedicated `tests/` directory or packaged module layout.

## Build, Test, and Development Commands
Use Python 3.10+ where possible.

- `python -m pip install requests`: installs the only external runtime dependency used by the scraper.
- `python reddit_spider.py`: runs the scraper with the sample query in the `__main__` block and writes `reddit_pain_points_prompt.txt`.
- `python -m py_compile reddit_spider.py`: performs a quick syntax check without contacting Reddit.

If you add dependencies, document them in a `requirements.txt` file and update this section.

## Coding Style & Naming Conventions
Follow standard Python style: 4-space indentation, `snake_case` for functions and variables, and clear module-level constants for reusable configuration such as URLs, headers, limits, and output paths. Keep network, filtering, and formatting logic separated into small functions. Use UTF-8 for source files and generated text, especially because the script includes Chinese-language prompts and comments.

## Testing Guidelines
No automated tests are currently present. For new logic, add focused tests under `tests/` using `pytest`, with names like `test_fetch_reddit_pain_points.py` or `test_generate_prompt_for_llm.py`. Mock `requests.get` for scraper tests so tests do not depend on Reddit availability or rate limits. At minimum, run `python -m py_compile reddit_spider.py` after changes.

## Commit & Pull Request Guidelines
This directory is not currently a Git repository, so no existing commit convention can be inferred. Use short, imperative commit subjects such as `Add Reddit response validation` or `Refactor prompt generation`. Pull requests should include a brief change summary, the commands run for verification, and sample output when scraper behavior changes.

## Security & Configuration Tips
Do not commit secrets, API tokens, or large scraped datasets. The current script does not require Reddit API credentials. Keep request volume modest, set a descriptive `User-Agent` if this becomes a maintained tool, and handle HTTP failures gracefully.
