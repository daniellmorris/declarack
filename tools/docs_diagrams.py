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
    "Deployment selects one YAML source. Files merge and validate against adapter definitions. Reload activates configuration. The database holds runtime state separately.",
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
            ["Trusted code and bundled YAML", "Connections, operations and views"],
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
    "Definitions and references, not inherited settings",
    "Root and other environments place dashboards and fleet tools and group targets. Targets enable views. Dashboards query targets. Operations execute through adapters.",
    960,
    610,
    [
        (
            25,
            25,
            400,
            90,
            "Root environment = Home",
            [
                "Configures installation navigation",
                "Places dashboards and optional fleet tools",
            ],
        ),
        (
            535,
            25,
            400,
            90,
            "Other environments",
            ["Group existing targets", "Place dashboards and fleet tools"],
        ),
        (25, 195, 270, 85, "Shared dashboards", ["Sources name targets and reads"]),
        (
            345,
            195,
            270,
            85,
            "Fleet tool definitions",
            ["Run across assigned environment targets"],
        ),
        (665, 195, 270, 85, "Target definitions", ["Connection + enabled views"]),
        (
            25,
            375,
            270,
            85,
            "Installation tools",
            ["Settings, Targets, Checks, Operations"],
        ),
        (
            345,
            375,
            270,
            85,
            "Views and operations",
            ["Views invoke typed operations"],
        ),
        (665, 375, 270, 85, "Adapter executors", ["HTTP, Docker, SSH, Swarm jobs"]),
    ],
    [
        ("160,115 160,195", "places", 194, 160),
        ("350,115 350,150 480,150 480,195", "places", 443, 141),
        ("735,115 735,195", "groups", 772, 160),
        ("600,115 600,140 520,140 520,195", "places", 566, 132),
        ("610,115 610,165 190,165 190,195", "places", 533, 157),
        ("295,250 320,250 320,320 800,320 800,280", "queries targets", 520, 312),
        ("615,235 665,235", "runs on", 640, 220),
        ("800,280 800,345 480,345 480,375", "enables", 528, 338),
        ("615,420 665,420", "runs", 640, 405),
        ("55,115 12,115 12,420 25,420", "", 0, 0),
    ],
    [
        (
            480,
            505,
            "Root is a peer environment with special navigation capabilities, not an inheritance parent.",
        ),
        (
            480,
            535,
            "A target can belong to several environments or none. A dashboard can query targets outside its placement.",
        ),
        (
            480,
            565,
            "Checks name targets independently. Navigation placement does not grant or deny permissions.",
        ),
    ],
)
diagram(
    "configuration-editing",
    "Local configuration editing workflow",
    "Edit a draft, validate the full merge, review diffs, save with a revision check, then reload to change the running system. Source history can restore a draft.",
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
