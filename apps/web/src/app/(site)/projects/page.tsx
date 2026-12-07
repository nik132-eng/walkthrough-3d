import { redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import NewProject from "./NewProject";

export const dynamic = "force-dynamic";

/** SaaS: the signed-in user's own projects (houses they created) and "New project". */
export default async function Projects() {
  const user = await currentUser();
  if (!user) redirect("/login?next=/projects");
  const projects = await db.house.findMany({
    where: { ownerId: user.id }, orderBy: { createdAt: "desc" },
    include: { jobs: { orderBy: { createdAt: "desc" }, take: 1 } },
  });
  return (
    <>
      <h1>Your projects</h1>
      <p><a href="/">Home</a></p>
      {projects.length === 0 ? <p>No projects yet. Start one: name it, upload your floor plan, trace it, build.</p> : (
        <ul>
          {projects.map((p) => (
            <li key={p.id}>
              <a href={`/projects/${p.id}`}>{p.name}</a>{" "}
              <span className="muted">{p.jobs[0] ? `build ${p.jobs[0].status.toLowerCase()}` : "not built"}{p.activeVersion > 0 ? ` · live v${p.activeVersion}` : ""}</span>
            </li>
          ))}
        </ul>
      )}
      <h2>New project</h2>
      <NewProject />
    </>
  );
}
