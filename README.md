# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/brokenpip3/lotb/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                  |    Stmts |     Miss |   Cover |   Missing |
|-------------------------------------- | -------: | -------: | ------: | --------: |
| lotb/common/commands.py               |        9 |        0 |    100% |           |
| lotb/common/config.py                 |       33 |        0 |    100% |           |
| lotb/common/plugin\_class.py          |      156 |        3 |     98% |69-70, 117 |
| lotb/common/tools.py                  |       63 |        4 |     94% |73, 106-108 |
| lotb/common/version.py                |        2 |        2 |      0% |       1-3 |
| lotb/lotb.py                          |      199 |       14 |     93% |61-62, 71-72, 76-77, 119-123, 227-228, 258 |
| lotb/plugins/\_llm/\_\_init\_\_.py    |        5 |        0 |    100% |           |
| lotb/plugins/\_llm/assistant.py       |      289 |       43 |     85% |50-52, 62, 65, 71-72, 131-137, 155, 160, 163, 185, 198, 220, 264, 275, 318-327, 360-361, 369-372, 381, 388-389, 404, 407-408, 412-413 |
| lotb/plugins/\_llm/config.py          |       31 |        2 |     94% |    28, 30 |
| lotb/plugins/\_llm/history.py         |       26 |        3 |     88% |32, 65, 69 |
| lotb/plugins/\_llm/mcp\_manager.py    |      103 |        1 |     99% |        70 |
| lotb/plugins/\_llm/memory.py          |       76 |        2 |     97% |   83, 181 |
| lotb/plugins/\_llm/memory\_jobs.py    |       67 |       10 |     85% |68-70, 97-99, 102-105 |
| lotb/plugins/\_llm/prompts.py         |       11 |        0 |    100% |           |
| lotb/plugins/\_llm/quoted\_message.py |       42 |        0 |    100% |           |
| lotb/plugins/\_llm/simple.py          |       73 |       11 |     85% |36, 39, 52-53, 85, 96-98, 101-103 |
| lotb/plugins/\_llm/tool\_handler.py   |       96 |       11 |     89% |34, 55, 59-61, 66-69, 75-77, 138 |
| lotb/plugins/image.py                 |      182 |       11 |     94% |37-40, 98-99, 135, 143, 159, 237-238 |
| lotb/plugins/llm.py                   |      123 |       23 |     81% |42-43, 60, 90, 110-112, 114, 121, 129, 144-145, 147, 150-151, 155, 169-170, 173-174, 180-182 |
| lotb/plugins/memo.py                  |       88 |       10 |     89% |64, 135-138, 144-145, 153-154, 166 |
| lotb/plugins/notes.py                 |       71 |        9 |     87% |49, 58, 64, 66, 74, 102-103, 108, 125 |
| lotb/plugins/prometheus\_alerts.py    |       95 |       16 |     83% |23, 40-42, 81-82, 88-89, 110, 114-119, 141-142 |
| lotb/plugins/quote.py                 |       83 |        3 |     96% |77, 138-140 |
| lotb/plugins/readwise.py              |       54 |        4 |     93% |     69-73 |
| lotb/plugins/remindme.py              |      198 |       27 |     86% |91-94, 102, 113-114, 141, 157, 159, 169, 171-173, 184-185, 190, 208, 219, 223, 225, 231-232, 297-298, 318, 347-348, 357 |
| lotb/plugins/rssfeed.py               |       59 |       10 |     83% |21, 23, 29, 70-72, 75-80, 86 |
| lotb/plugins/socialfix.py             |       51 |        3 |     94% | 71, 78-79 |
| lotb/plugins/tickets18.py             |      286 |       11 |     96% |76, 201, 238, 241-242, 244, 261, 276, 289, 314, 319 |
| lotb/plugins/welcome.py               |       22 |        0 |    100% |           |
| **TOTAL**                             | **2593** |  **233** | **91%** |           |

3 empty files skipped.


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/brokenpip3/lotb/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/brokenpip3/lotb/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/brokenpip3/lotb/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/brokenpip3/lotb/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Fbrokenpip3%2Flotb%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/brokenpip3/lotb/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.