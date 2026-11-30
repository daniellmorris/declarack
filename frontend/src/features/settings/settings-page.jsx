import RoleTemplates from "./role-templates";
import ConfigurationStorage from "./configuration-storage";
import ConfigurationSnippets from "./configuration-snippets";
import ConfigurationReview from "./configuration-review";
import ConfigurationHistory from "./configuration-history";
import React, { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Input,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Textarea,
} from "../../components/ui/primitives";

export default function SettingsPage({
  api,
  saved,
  initialPath,
  historyOpen = false,
}) {
  const [config, setConfig] = useState(null);
  const [review, setReview] = useState(null);
  const [reviewBody, setReviewBody] = useState(null);
  const [historyVersion, setHistoryVersion] = useState(0);
  const [rolesOpen, setRolesOpen] = useState(false);
  const [snippetsOpen, setSnippetsOpen] = useState(false);
  const [content, setContent] = useState("");
  const [testResults, setTestResults] = useState(null);
  const [sourceFile, setSourceFile] = useState("");
  const [sourceContent, setSourceContent] = useState("");
  const sourceOriginal =
    config?.files?.find((file) => file.path === sourceFile)?.yaml || "";
  const dirty = Boolean(
    config &&
      (content !== config.yaml ||
        (sourceFile && sourceContent !== sourceOriginal)),
  );
  const [newFile, setNewFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  useEffect(() => {
    api("v1/settings")
      .then((data) => {
        setConfig(data);
        setContent(data.yaml);
        if (
          initialPath &&
          data.files?.some((file) => file.path === initialPath)
        ) {
          setSourceFile(initialPath);
          setSourceContent(
            data.files.find((file) => file.path === initialPath).yaml,
          );
        }
      })
      .catch((error) => setStatus({ error: error.message }));
  }, []);
  async function readSource() {
    setBusy(true);
    setStatus(null);
    setTestResults(null);
    try {
      const next = await api("v1/settings");
      setConfig(next);
      setContent(next.yaml);
      setSourceFile("");
      setStatus({
        message:
          "Configuration read. Activate saved changes to update the running system.",
      });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function reloadSource() {
    setBusy(true);
    setStatus(null);
    setTestResults(null);
    try {
      const next = await api("v1/settings");
      const result = await api("v1/settings/reload", "POST", {
        revision: next.revision,
      });
      const active = await api("v1/settings");
      setConfig(active);
      setContent(active.yaml);
      setSourceFile("");
      await saved();
      setStatus({ message: result.message });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function reviewChanges() {
    setBusy(true);
    setStatus(null);
    setReview(null);
    const body = {
      revision: config.revision,
      yaml: newFile ? newFile.yaml : config.directory ? sourceContent : content,
      path: newFile ? newFile.path : config.directory ? sourceFile : undefined,
      existing: !newFile,
    };
    try {
      const result = await api("v1/settings/review", "POST", body);
      setReview(result);
      setReviewBody(body);
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function saveReviewed() {
    setBusy(true);
    setStatus(null);
    try {
      const next = await api("v1/settings/changes/save", "POST", {
        ...reviewBody,
        digest: review.digest,
      });
      setReview(null);
      setReviewBody(null);
      setNewFile(null);
      setHistoryVersion((value) => value + 1);
      if (next.local) {
        setConfig(next);
        setContent(next.yaml);
        setSourceFile(next.directory ? next.path : "");
        setSourceContent(
          next.directory
            ? next.files.find((file) => file.path === next.path)?.yaml || ""
            : "",
        );
      } else {
        setConfig(next);
        setContent(next.yaml);
      }
      setStatus({ message: next.message, url: next.url });
    } catch (error) {
      setStatus({ error: error.message });
      setReview(null);
    } finally {
      setBusy(false);
    }
  }
  async function saveNewFile() {
    return reviewChanges();
  }
  async function saveSource(save) {
    if (save) return reviewChanges();
    setBusy(true);
    setStatus(null);
    setTestResults(null);
    try {
      const body = {
        path: sourceFile,
        yaml: sourceContent,
        revision: config.revision,
        existing: true,
      };
      await api("v1/settings/files/validate", "POST", body);
      setStatus({
        message:
          "Source file is valid as part of the full merged configuration.",
      });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function apply(save) {
    if (save) return reviewChanges();
    setBusy(true);
    setStatus(null);
    try {
      await api("v1/settings/validate", "POST", { yaml: content });
      setStatus({ message: "Configuration is valid." });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function testConnection(event) {
    event.preventDefault();
    setBusy(true);
    setStatus(null);
    setTestResults(null);
    try {
      const result = await api("v1/settings/test", "POST", { yaml: content });
      setTestResults(result.results);
      setStatus({
        message: `${result.passed} passed, ${result.failed} failed. Configuration was not saved or applied.`,
      });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!dirty && !newFile) return;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, newFile]);
  const revisionPath = config?.directory
    ? sourceFile
    : config?.source_path || initialPath;
  return (
    <>
      <div className="page-head">
        <h1>{historyOpen ? "Revision history" : "Configuration"}</h1>
      </div>
      {historyOpen && config?.directory && (
        <label className="mb-4 block">
          Source file
          <Select
            value={sourceFile}
            onChange={(event) => {
              setSourceFile(event.target.value);
              setSourceContent(
                config.files.find((file) => file.path === event.target.value)
                  ?.yaml || "",
              );
            }}
          >
            <option value="">Choose a source file…</option>
            {config.files.map((file) => (
              <option key={file.path} value={file.path}>
                {file.path}
              </option>
            ))}
          </Select>
        </label>
      )}
      {historyOpen && config && (
        <ConfigurationHistory
          api={api}
          path={revisionPath || (!config.directory ? "__single__" : "")}
          disabled={
            busy ||
            dirty ||
            Boolean(newFile) ||
            Boolean(review) ||
            (!config.editable && !config.writable)
          }
          refresh={historyVersion}
          onDraft={(draft) => {
            if (config.directory) setSourceContent(draft.yaml);
            else setContent(draft.yaml);
            setReview(null);
            setStatus({ message: draft.message });
            window.location.hash = "#/settings";
          }}
        />
      )}
      {rolesOpen && !historyOpen && (
        <RoleTemplates
          api={api}
          disabled={busy || dirty || Boolean(newFile) || Boolean(review)}
          onSaved={readSource}
        />
      )}
      <Card className={`detail-body ${historyOpen ? "hidden" : ""}`}>
        <div className="row-actions">
          <Button
            variant="outline"
            aria-expanded={snippetsOpen}
            onClick={() => setSnippetsOpen((value) => !value)}
          >
            Example snippets
          </Button>
          <Button
            variant="outline"
            aria-expanded={rolesOpen}
            onClick={() => setRolesOpen((value) => !value)}
          >
            Role templates
          </Button>
          <Button asChild variant="outline">
            <a href="#/~integrations">Add integration</a>
          </Button>
          <Button
            variant="outline"
            disabled={busy || dirty || Boolean(review)}
            onClick={readSource}
          >
            {config?.managed ? "Read configuration" : "Read source files"}
          </Button>
          {config?.creatable && (
            <Button
              variant="outline"
              disabled={busy || dirty || Boolean(newFile) || Boolean(review)}
              onClick={() => {
                setNewFile({
                  path: "",
                  yaml: "# New Declarack configuration fragment\n",
                });
                setStatus(null);
              }}
            >
              New file
            </Button>
          )}
          {config?.reloadable && (
            <Button
              disabled={busy || Boolean(newFile) || dirty || Boolean(review)}
              onClick={reloadSource}
            >
              <RefreshCw aria-hidden="true" />
              {config?.managed
                ? "Activate configuration"
                : "Reload configuration"}
            </Button>
          )}
        </div>
        {config?.managed && (
          <ConfigurationStorage
            key={config.revision}
            config={config}
            api={api}
            disabled={busy || dirty || Boolean(newFile) || Boolean(review)}
            setBusy={setBusy}
            changed={readSource}
            activated={saved}
          />
        )}
        {snippetsOpen && <ConfigurationSnippets />}
        {dirty && (
          <Alert>
            Save or discard your draft before activating saved configuration.{" "}
            <Button
              variant="outline"
              disabled={busy || Boolean(review)}
              onClick={() => {
                setContent(config.yaml);
                setSourceContent(sourceOriginal);
                setStatus(null);
              }}
            >
              Discard draft
            </Button>
          </Alert>
        )}
        {config?.directory && (
          <>
            <Alert>
              {config.files.length} YAML documents merged in filename order.
              Mappings merge recursively; later lists and scalars replace
              earlier values.
              {config.managed
                ? " Select a document, review and save it to the database, then activate configuration. A writable source mount is needed only when write-back is enabled."
                : " Select a source file, save it, then reload. A writable mount and DECLARACK_CONFIG_EDIT=1 enable editing."}
            </Alert>
            <label className="grid gap-2 text-sm">
              Configuration source
              <Select
                aria-label="Configuration source"
                disabled={busy || dirty || Boolean(newFile) || Boolean(review)}
                value={sourceFile}
                onChange={(event) => {
                  setSourceFile(event.target.value);
                  setSourceContent(
                    config.files.find(
                      (file) => file.path === event.target.value,
                    )?.yaml || "",
                  );
                  setStatus(null);
                }}
              >
                <option value="">Merged configuration</option>
                {config.files.map((file) => (
                  <option key={file.path} value={file.path}>
                    {file.path}
                  </option>
                ))}
              </Select>
            </label>
          </>
        )}
        {newFile && !review && (
          <form
            className="editor-form"
            onSubmit={(event) => {
              event.preventDefault();
              saveNewFile();
            }}
          >
            <h2>New configuration file</h2>
            <label>
              Relative file path
              <Input
                aria-label="Relative file path"
                placeholder="features/grafana-alerts.yaml"
                value={newFile.path}
                required
                disabled={busy}
                onChange={(event) =>
                  setNewFile((previous) => ({
                    ...previous,
                    path: event.target.value,
                  }))
                }
              />
            </label>
            <label>
              New file YAML
              <Textarea
                aria-label="New file YAML"
                rows={18}
                spellCheck={false}
                value={newFile.yaml}
                disabled={busy}
                onChange={(event) =>
                  setNewFile((previous) => ({
                    ...previous,
                    yaml: event.target.value,
                  }))
                }
              />
            </label>
            <p className="text-xs text-muted-foreground">
              The full merge is validated before creation. Existing files are
              never overwritten. Creating the file does not apply it until you
              reload configuration.
            </p>
            <div className="row-actions">
              <Button type="submit" disabled={busy || !newFile.path}>
                Review new file
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => {
                  setNewFile(null);
                  setStatus(null);
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}
        {config && !newFile && !review && (
          <div className="editor-form">
            <label>
              {config.directory
                ? sourceFile || "Merged system configuration YAML"
                : "System configuration YAML"}
              <Textarea
                rows="24"
                spellCheck={false}
                readOnly={
                  config.directory
                    ? !sourceFile || !config.editable
                    : !config.writable
                }
                value={config.directory && sourceFile ? sourceContent : content}
                onChange={(event) => {
                  if (config.directory) setSourceContent(event.target.value);
                  else setContent(event.target.value);
                  setTestResults(null);
                  setReview(null);
                }}
              />
            </label>
            <div className="row-actions">
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  config.directory && sourceFile
                    ? saveSource(false)
                    : apply(false)
                }
              >
                {config.directory
                  ? sourceFile
                    ? "Validate file"
                    : "Validate merged configuration"
                  : "Validate"}
              </Button>
              {config.directory && sourceFile && config.editable && (
                <Button
                  disabled={busy || !dirty}
                  onClick={() => saveSource(true)}
                >
                  Review & save file
                </Button>
              )}
              {config.writable && (
                <Button disabled={busy} onClick={() => apply(true)}>
                  {config.applyLabel || "Save settings"}
                </Button>
              )}
            </div>
          </div>
        )}
        {config && (
          <form className="editor-form" onSubmit={testConnection}>
            <p className="text-sm text-muted-foreground">
              Test every target in the configuration shown here. This does not
              save or apply changes.
            </p>
            <Button
              variant="outline"
              disabled={busy || Boolean(newFile) || (config.directory && dirty)}
            >
              Test all connections
            </Button>
          </form>
        )}
        {review && (
          <ConfigurationReview
            review={review}
            busy={busy}
            onSave={saveReviewed}
            onCancel={() => {
              setReview(null);
              setReviewBody(null);
            }}
          />
        )}
        {testResults && (
          <div aria-live="polite">
            <Table aria-label="Connection test results">
              <TableHeader>
                <TableRow>
                  <TableHead>Target</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead>Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {testResults.map((result) => (
                  <TableRow key={result.id}>
                    <TableCell>
                      {result.label}
                      <div className="text-xs text-muted-foreground">
                        {result.id}
                      </div>
                    </TableCell>
                    <TableCell>
                      <Badge variant={result.ok ? "secondary" : "destructive"}>
                        {result.ok ? "Passed" : "Failed"}
                      </Badge>
                    </TableCell>
                    <TableCell>{result.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        {status && (
          <Alert
            variant={status.error ? "destructive" : "default"}
            role={status.error ? "alert" : "status"}
          >
            {status.error || status.message}
            {status.url && (
              <a className="view-link" href={status.url}>
                View pull request
              </a>
            )}
          </Alert>
        )}
      </Card>
    </>
  );
}
