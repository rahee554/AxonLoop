# File structure

<One sentence: how the repository is organised (e.g. "a library crate with optional features, tests by kind, docs for users and developers").>

```text
<project>/
├── <folder>/            <what it holds; when you touch it>
│   ├── <file>           <one line>
│   └── <folder>/        <one line>
├── tests/               <test kinds and how to run them>
├── docs/                user and developer docs (start at GUIDE.md)
└── <manifest>           <dependencies and features>
```

## Where things live
| You want to… | Look in |
|---|---|
| change <feature> | `src/<path>` |
| add a test | `tests/<kind>/` |
| change configuration | `<path>` |
| add a migration | `<path>` |

## Conventions
- <naming rule, e.g. "one module per concern; files are snake_case">
- <where new code goes>

## Planned moves
| Current | Target | Why |
|---|---|---|
