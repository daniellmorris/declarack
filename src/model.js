export const paths = {
  logo: '<path d="m12 2 9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5"/>',
  overview: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  services: '<rect x="3" y="4" width="18" height="6" rx="1"/><rect x="3" y="14" width="18" height="6" rx="1"/><path d="M7 7h.01M7 17h.01"/>',
  nodes: '<rect x="9" y="3" width="6" height="6" rx="1"/><rect x="3" y="15" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><path d="M12 9v3M6 15v-3h12v3"/>',
  stacks: '<path d="m12 3 9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5"/>',
  tasks: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  networks: '<circle cx="12" cy="5" r="2"/><circle cx="5" cy="18" r="2"/><circle cx="19" cy="18" r="2"/><path d="m11 7-5 9m7-9 5 9M7 18h10"/>',
  volumes: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"/>',
  containers: '<path d="m12 3 9 5v8l-9 5-9-5V8z M3 8l9 5 9-5 M12 13v8"/>',
  refresh: '<path d="M20 7v5h-5 M4 17v-5h5 M6 8a7 7 0 0 1 12-2l2 6 M4 12l2 6a7 7 0 0 0 12-2"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>'
};
const demoNodes = [
  ['n1', 'manager-01', 'manager', 'leader', 'ready', 'active', '10.0.1.10'],
  ['n2', 'worker-01', 'worker', '', 'ready', 'active', '10.0.1.11'],
  ['n3', 'worker-02', 'worker', '', 'ready', 'active', '10.0.1.12'],
  ['n4', 'worker-03', 'worker', '', 'ready', 'active', '10.0.1.13']
].map(([id,name,role,leader,status,availability,addr]) => ({ id,name,role,leader,status,availability,addr }));
const demoServices = [
  ['s1', 'gateway', 'traefik:v3.3', 'edge', 2, 2],
  ['s2', 'web', 'nginx:1.27-alpine', 'frontend', 3, 3],
  ['s3', 'api', 'ghcr.io/example/api:2.8.1', 'backend', 4, 4],
  ['s4', 'redis', 'redis:7.4-alpine', 'backend', 1, 1],
  ['s5', 'queue-worker', 'ghcr.io/example/worker:2.8.1', 'backend', 1, 2],
  ['s6', 'postgres', 'postgres:16-alpine', 'backend', 1, 1]
].map(([id,name,image,stack,running,desired]) => ({id,name,image,stack,running,desired,mode:'replicated'}));
const demoStarted = Date.now();
const demoTasks = demoServices.flatMap((service, index) => Array.from({ length: service.desired }, (_, slot) => ({
  id: service.id + '-' + (slot + 1), name: service.name + '.' + (slot + 1),
  node: demoNodes[(index + slot) % demoNodes.length].name, status: slot < service.running ? 'running' : 'preparing',
  desired: 'running', time: new Date(demoStarted - (index * 71 + slot * 35 + 20) * 1000).toISOString()
})));
export function normalize(raw) {
  if (raw.mode === 'demo') return { mode: 'demo', name: 'production-swarm', nodes: demoNodes, services: demoServices, tasks: demoTasks, containers: [
    { id: 'demo-gateway', name: 'edge_gateway.1', image: 'traefik:v3.3', status: 'running', detail: 'Up 3 hours' },
    { id: 'demo-redis', name: 'backend_redis.1', image: 'redis:7.4-alpine', status: 'running', detail: 'Up 1 hour' }
  ] };
  const nodes = raw.nodes.map(n => ({id:n.ID, name:n.Description?.Hostname || n.ID, role:n.Spec.Role, leader:n.ManagerStatus?.Leader ? 'leader' : '', status:n.Status.State, availability:n.Spec.Availability, addr:n.Status.Addr}));
  const services = raw.services.map(s => {
    const stack = s.Spec.Labels?.['com.docker.stack.namespace'] || '';
    const replicated = s.Spec.Mode.Replicated;
    const mode = replicated ? 'replicated' : s.Spec.Mode.Global ? 'global' : 'job';
    const tasks = raw.tasks.filter(t => t.ServiceID === s.ID);
    return { id:s.ID, name:s.Spec.Name, image:s.Spec.TaskTemplate.ContainerSpec.Image.split('@')[0], stack, mode,
      running:s.ServiceStatus?.RunningTasks ?? tasks.filter(t => t.Status.State === 'running').length,
      desired:s.ServiceStatus?.DesiredTasks ?? replicated?.Replicas ?? tasks.filter(t => t.DesiredState === 'running').length };
  });
  const serviceNames = new Map(services.map(service => [service.id, service.name]));
  const nodeNames = new Map(nodes.map(node => [node.id, node.name]));
  const tasks = raw.tasks.map(t => ({ id:t.ID, name:(serviceNames.get(t.ServiceID) || t.ServiceID) + (t.Slot ? '.' + t.Slot : ''), node:nodeNames.get(t.NodeID) || t.NodeID || 'Unassigned', status:t.Status.State, desired:t.DesiredState, time:t.Status.Timestamp, error:t.Status.Err }));
  const containers = raw.containers.map(c => ({ id:c.Id, name:c.Names[0]?.replace(/^\//, '') || c.Id, image:c.Image, status:c.State, detail:c.Status }));
  return { ...raw, nodes, services, tasks, containers };
}

