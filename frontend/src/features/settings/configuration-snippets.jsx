import React, { useState } from "react";
import { BookOpen, Check, Copy } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";
import catalog from "../../../../configurations/snippets/catalog.json";

const sources = import.meta.glob("../../../../configurations/snippets/*.yaml", {
  query: "?raw",
  import: "default",
  eager: true,
});
export const snippets = catalog.map((entry) => ({
  ...entry,
  yaml: sources[`../../../../configurations/snippets/${entry.id}.yaml`],
}));
const categories = [...new Set(snippets.map((entry) => entry.category))];

export default function ConfigurationSnippets() {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState(snippets[0].id);
  const [copied, setCopied] = useState("");
  const [error, setError] = useState("");
  const filtered = snippets.filter(
    (entry) =>
      (!category || entry.category === category) &&
      `${entry.title} ${entry.description} ${entry.category} ${entry.notes} ${entry.yaml}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  const snippet = snippets.find((entry) => entry.id === selected);
  function choose(id) {
    setSelected(id);
    setCopied("");
    setError("");
  }
  async function copy() {
    setCopied("");
    setError("");
    try {
      await navigator.clipboard.writeText(snippet.yaml);
      setCopied(snippet.id);
    } catch {
      setError(
        "Clipboard access is unavailable. Select and copy the YAML below.",
      );
    }
  }
  return (
    <Card className="space-y-4 p-4" aria-label="Configuration snippets">
      <h2 className="flex items-center gap-2">
        <BookOpen className="size-4" aria-hidden="true" />
        Configuration snippets
      </h2>
      <p className="text-sm text-muted-foreground">
        Browse, adapt and copy examples. Nothing is saved or applied here. Add
        prerequisite snippets as separate files first, then paste this example
        into a new file or merge it into your draft. Review before saving.
      </p>
      <div className="flex flex-wrap gap-3">
        <Input
          className="flex-1"
          aria-label="Search configuration snippets"
          placeholder="Search examples, JSONata, Docker, checks…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Select
          aria-label="Snippet category"
          value={category}
          onChange={(event) => setCategory(event.target.value)}
        >
          <option value="">All categories</option>
          {categories.map((value) => (
            <option key={value}>{value}</option>
          ))}
        </Select>
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(220px,1fr)_minmax(0,2fr)]">
        <div
          className="max-h-96 space-y-1 overflow-auto"
          aria-label="Snippet results"
        >
          <p className="text-xs text-muted-foreground" aria-live="polite">
            {filtered.length} examples
          </p>
          {!filtered.length && (
            <p>No matching snippets. Try another search or category.</p>
          )}
          {filtered.map((entry) => (
            <button
              type="button"
              key={entry.id}
              aria-pressed={selected === entry.id}
              onClick={() => choose(entry.id)}
              className={`block w-full rounded-md border p-3 text-left text-sm focus-visible:ring-2 focus-visible:ring-ring ${selected === entry.id ? "border-primary bg-primary/10" : "border-transparent hover:bg-elevated"}`}
            >
              <span className="block font-medium">{entry.title}</span>
              <span className="text-xs text-muted-foreground">
                {entry.category}
              </span>
            </button>
          ))}
        </div>
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3>{snippet.title}</h3>
            <Badge>{snippet.category}</Badge>
          </div>
          <p className="text-sm">{snippet.description}</p>
          {snippet.requires.length > 0 && (
            <div className="text-sm">
              <p>
                Requires these examples (including their prerequisites), or
                equivalent existing definitions:
              </p>
              <div className="flex flex-wrap gap-2">
                {snippet.requires.map((id) => (
                  <Button key={id} variant="outline" onClick={() => choose(id)}>
                    {snippets.find((entry) => entry.id === id).title}
                  </Button>
                ))}
              </div>
            </div>
          )}
          <Alert>{snippet.notes}</Alert>
          <p className="text-xs text-muted-foreground">
            Suggested filename: {snippet.id}.yaml. Files merge in filename
            order; use a later filename for overrides. Lists replace earlier
            lists. Rename example IDs consistently when reusing existing targets
            or adding another instance.
          </p>
          <Button variant="outline" onClick={copy}>
            {copied === snippet.id ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied === snippet.id ? "Copied YAML" : "Copy YAML"}
          </Button>
          <span className="sr-only" role="status">
            {copied === snippet.id ? "YAML copied to clipboard." : ""}
          </span>
          {error && <Alert variant="destructive">{error}</Alert>}
          <Textarea
            aria-label="Example snippet YAML"
            readOnly
            spellCheck={false}
            value={snippet.yaml}
            rows={18}
            className="w-full font-mono text-xs"
          />
        </div>
      </div>
    </Card>
  );
}
