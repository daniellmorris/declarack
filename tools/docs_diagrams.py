"""Regenerate the static configuration guide diagrams without JS or extra dependencies."""

from html import escape
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "docs/site/assets/diagrams"
root.mkdir(exist_ok=True)


def diagram(name, title, description, w, h, boxes, arrows, notes=()):
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>',
        '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0L8 4L0 8" fill="#94a3b8"/></marker></defs>',
        f'<rect width="{w}" height="{h}" rx="12" fill="#0f172a"/>',
        '<g font-family="system-ui, sans-serif" font-size="15" text-anchor="middle">',
    ]
    for points, label, lx, ly in arrows:
        out.append(
            f'<polyline points="{points}" fill="none" stroke="#94a3b8" stroke-width="2" marker-end="url(#arrow)"/>'
        )
        if label:
            out.append(
                f'<text x="{lx}" y="{ly}" fill="#cbd5e1" font-size="13">{escape(label)}</text>'
            )
    for x, y, bw, bh, title, lines in boxes:
        out.append(
            f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="8" fill="#1e293b" stroke="#5ee0b2"/>'
        )
        out.append(
            f'<text x="{x + bw / 2}" y="{y + 27}" fill="#a7f3d0" font-weight="600">{escape(title)}</text>'
        )
        for index, line in enumerate(lines):
            out.append(
                f'<text x="{x + bw / 2}" y="{y + 51 + index * 21}" fill="#f1f5f9" font-size="13">{escape(line)}</text>'
            )
    for x, y, text in notes:
        out.append(
            f'<text x="{x}" y="{y}" fill="#cbd5e1" font-size="13">{escape(text)}</text>'
        )
    out.extend(["</g>", "</svg>"])
    (root / (name + ".svg")).write_text("\n".join(out) + "\n")


diagram(
    "configuration-layers",
    "From deployment to the running interface",
    "Deployment selects one YAML source. Files merge and validate against adapter definitions. Explicit activation selects the saved database revision. The database also holds runtime state.",
    860,
    515,
    [
        (
            25,
            25,
            500,
            80,
            "1. Deployment / bootstrap",
            ["Config path, database URL, mounts and credential files"],
        ),
        (
            25,
            145,
            500,
            80,
            "2. Import sources (optional after setup)",
            ["File/folder, Git or Swarm configuration"],
        ),
        (
            25,
            265,
            500,
            80,
            "3. Database configuration revisions",
            ["Original YAML documents + saved / active pointers"],
        ),
        (
            25,
            385,
            500,
            80,
            "4. Running interface and execution",
            ["Activate a saved revision; restart reads the active database revision"],
        ),
        (
            575,
            145,
            260,
            100,
            "Adapter definitions",
            ["Trusted code and bundled YAML", "Operations, views and page templates"],
        ),
        (
            575,
            365,
            260,
            100,
            "Runtime tables / documents",
            ["Same SQLite / PostgreSQL database", "Sources, checks, runs and history"],
        ),
    ],
    [
        ("275,105 275,145", "first / force", 330, 130),
        ("25,65 10,65 10,305 25,305", "", 0, 0),
        ("275,225 275,265", "validate + import", 347, 250),
        ("275,345 275,385", "activate", 315, 370),
        ("575,195 550,195 550,305 525,305", "", 0, 0),
        ("525,425 575,425", "", 0, 0),
    ],
    [
        (
            430,
            495,
            "Normal restart uses the active database revision; files supply imports or optional write-back.",
        )
    ],
)
diagram(
    "configuration-references",
    "System configuration relationships",
    "Environments place pages and group targets. Targets enable page templates. Pages bind reusable views, forms and read sources to targets. Views and pages call operations, which execute through adapters. Credentials, roles, checks and batches reference the same targets and operations.",
    1000, 1000,
    [
        (35, 30, 430, 100, "Environments", ["Group target IDs and expose page IDs", "Root controls Home; it is not a parent"]),
        (35, 205, 430, 125, "Pages", ["Layouts, routes and navigation", "Bind views, forms and read sources to targets", "May contain zero, one or several views"]),
        (35, 405, 430, 100, "Reusable views", ["Inventory, details, actions and forms", "JSONata display mappings; no fixed target"]),
        (35, 605, 430, 100, "Operations", ["Typed reads / writes and result normalization", "Provider bindings select adapter executors"]),
        (35, 805, 430, 100, "Adapter packages", ["Connections and execution mechanisms", "Bundled operations, views and page templates"]),
        (565, 205, 400, 125, "Targets", ["Named connections to real systems", "Enable page templates with pages: [...]", "A page binds instances to concrete target IDs"]),
        (565, 405, 400, 100, "Credentials", ["Named inline or file-backed profiles", "Targets and tunnels select credential IDs"]),
        (565, 605, 400, 100, "Roles", ["Grant operations on selected targets", "Users have role assignments in the database"]),
        (565, 805, 400, 100, "Checks and batches", ["Call operations on configured targets", "Batch targets may be environment-derived"]),
    ],
    [
        ("250,130 250,205", "exposes", 300, 170),
        ("465,80 765,80 765,205", "groups", 615, 67),
        ("565,240 465,240", "enables", 515, 227),
        ("465,300 565,300", "binds", 515, 287),
        ("250,330 250,405", "contains", 300, 371),
        ("765,330 765,405", "references", 825, 371),
        ("250,505 250,605", "invokes", 300, 560),
        ("565,655 465,655", "permits", 515, 642),
        ("250,705 250,805", "executes via", 310, 762),
        ("565,855 515,855 515,690 465,690", "", 0, 0),
    ],
    [(500, 945, "Pages can call operations directly through forms and read sources; a view is optional."),
     (500, 974, "References are not inherited settings. Navigation placement never grants permission.")],
)
diagram(
    "configuration-editing",
    "Local configuration editing workflow",
    "Edit a draft, validate the full merge, review diffs, save with a revision check, then activate to change the running system. Source history can restore a draft.",
    900,
    440,
    [
        (25, 35, 250, 85, "1. Edit a draft", ["Environment form or YAML editor"]),
        (
            325,
            35,
            250,
            85,
            "2. Validate the full merge",
            ["References, inputs and schemas"],
        ),
        (
            625,
            35,
            250,
            85,
            "3. Review differences",
            ["Source file + effective configuration"],
        ),
        (
            625,
            220,
            250,
            85,
            "4. Save the reviewed revision",
            ["Store immutable documents in DB", "Local revision history recorded"],
        ),
        (
            325,
            220,
            250,
            85,
            "5. Activate configuration",
            ["Optional file write-back first"],
        ),
        (
            25,
            220,
            250,
            85,
            "6. Updated running system",
            ["Navigation and behavior change"],
        ),
    ],
    [
        ("275,78 325,78", "", 0, 0),
        ("575,78 625,78", "", 0, 0),
        ("750,120 750,220", "Save does not activate", 640, 175),
        ("625,260 575,260", "", 0, 0),
        ("325,260 275,260", "", 0, 0),
    ],
    [
        (
            450,
            355,
            "Saved and active DB revisions are separate. Restore history into a draft before activation.",
        ),
        (
            450,
            385,
            "File write-back uses recovery journaling. External source publication and imports are explicit.",
        ),
    ],
)

diagram(
    'page-composition',
    'Pages compose reusable management views and independent forms',
    'An environment exposes pages. Pages bind views and forms to targets. Operations execute through adapters.',
    1120, 540,
    [
        (35, 45, 300, 95, 'Environment', ['Target groups and navigation', 'Exposes pages']),
        (405, 45, 300, 95, 'Page', ['Layout, routes and sources', 'Explicit target bindings']),
        (775, 45, 300, 95, 'Target', ['Connection settings', 'Credential references']),
        (35, 230, 300, 110, 'Reusable view', ['Inventory, details and forms', 'Actions and selectors']),
        (405, 230, 300, 110, 'Standalone form / data block', ['A page needs no reusable view', 'Metrics, charts, tables, actions']),
        (775, 230, 300, 110, 'Operations', ['Typed reads and writes', 'Optional result normalization']),
        (775, 405, 300, 90, 'Adapters', ['Docker, Swarm, SSH, HTTP', 'Execution mechanisms']),
    ],
    [
        ('335,92 405,92', 'exposes', 370, 75),
        ('705,92 775,92', 'binds', 740, 75),
        ('455,140 455,175 185,175 185,230', 'contains', 310, 163),
        ('555,140 555,230', '', 0, 0),
        ('185,340 185,365 755,365 755,315 775,315', 'calls operations', 520, 390),
        ('705,285 775,285', 'calls', 740, 268),
        ('925,340 925,405', 'executes', 970, 377),
    ],
    [(35, 440, 'After successful actions, refresh named page sources or view instances.'),
     (35, 470, 'Backend operation permissions remain authoritative on every call.')],
)

diagram(
    "operation-execution",
    "From a configured action to a refreshed page",
    "A page view or form calls a named operation on a target. The backend checks permission and inputs, then executes the compatible adapter binding using that target connection and credential references. Results return to the interface; successful writes refresh configured destinations. Reads and scheduled checks share the same operation boundary.",
    900, 850,
    [
        (90, 30, 720, 90, "1. Page view or standalone form", ["Calls an operation ID + explicit target ID + inputs"]),
        (90, 175, 720, 90, "2. Backend permission and input checks", ["User role grants, enabled target capabilities and typed inputs"]),
        (90, 320, 720, 90, "3. Operation binding → adapter executor", ["Compatible provider binding defines the request, command or workflow"]),
        (90, 465, 720, 90, "4. Target connection → upstream system", ["Resolve credential references; connect via socket, SSH or HTTP"]),
        (90, 610, 720, 110, "5. Result → page", ["Optional operation map normalizes data; UI expressions render it", "Successful writes refresh own inventory and named sources / view instances"]),
    ],
    [("450,120 450,175", "request", 500, 151),
     ("450,265 450,320", "authorized", 510, 296),
     ("450,410 450,465", "execute", 500, 441),
     ("450,555 450,610", "result", 500, 586)],
    [(450, 770, "Page placement and hidden buttons do not replace backend authorization."),
     (450, 800, "Checks and batches reuse operations; Swarm node-local work uses jobs, never worker SSH.")],
)
