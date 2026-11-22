import React from "react";
import { pageLink } from "../../lib/page-placement.mjs";
import Environments from "./target-cards";
import { Alert, Button, Card } from "../../components/ui/primitives";

export default function EnvironmentGroups({
  environments,
  environment,
  featureId,
  targets,
  pages,
  ...props
}) {
  if (featureId && !environment)
    return <Alert variant="destructive">Environment not found.</Alert>;
  if (environment)
    return (
      <>
        <div className="mb-4 flex flex-wrap gap-2">
          {environment.pages.map((id) => (
            <Button asChild variant="outline" key={id}>
              <a href={pageLink(id, environment.id)}>
                {pages.find((page) => page.id === id)?.title || id}
              </a>
            </Button>
          ))}
        </div>
        {(environment.id !== "root" || environment.targets.length > 0) && (
          <Environments
            {...props}
            targets={targets.filter((target) =>
              environment.targets.includes(target.id),
            )}
            title={environment.label}
          />
        )}
        {environment.id === "root" && (
          <EnvironmentGroups
            {...props}
            environments={environments.filter((entry) => entry.id !== "root")}
            targets={targets}
            pages={pages}
          />
        )}
      </>
    );
  return (
    <>
      <div className="page-head">
        <h1>Environments</h1>
      </div>
      <div className="environments-grid">
        {environments.map((entry) => (
          <Card className="detail-body" key={entry.id}>
            <h2>
              <a
                className="view-link"
                href={"#/environments/" + encodeURIComponent(entry.id)}
              >
                {entry.label}
              </a>
            </h2>
            <p>{entry.targets.length} targets</p>
            <div className="flex flex-wrap gap-2">
              {entry.targets.map((id) => {
                const target = targets.find((item) => item.id === id);
                return (
                  <Button variant="outline" asChild key={id}>
                    <a href={props.link(id, target?.features[0]?.id)}>
                      {target?.label || id}
                    </a>
                  </Button>
                );
              })}
            </div>
            {entry.pages.map((id) => (
              <a className="view-link" key={id} href={pageLink(id, entry.id)}>
                {pages.find((page) => page.id === id)?.title || id}
              </a>
            ))}
          </Card>
        ))}
      </div>
      {!environments.length && (
        <Alert>
          No environments defined. Connections are available under Targets, and
          checks can use any target.
        </Alert>
      )}
    </>
  );
}
