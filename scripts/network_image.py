"""Generate the home page graphic: a sparse grey network with one dense blue (coordinated) cluster.

    python3 scripts/network_image.py static/img/network.svg

Change the seed or BLUE below for a different picture or colour."""
import math
import random
import sys

random.seed(7)
SIZE, PAD = 600, 14
BLUE, GREY_NODE, GREY_EDGE = "#2337ff", "#111111", "#c8c8c8"

# Background nodes on a jittered grid so the square is filled evenly
nodes = []
cells = 9
step = (SIZE - 2 * PAD) / cells
for i in range(cells):
    for j in range(cells):
        if random.random() < 0.18:
            continue
        x = PAD + (i + 0.5) * step + random.uniform(-0.38, 0.38) * step
        y = PAD + (j + 0.5) * step + random.uniform(-0.38, 0.38) * step
        nodes.append((x, y))

# Coordinated cluster: tight group of nodes, slightly right of centre
cx, cy, r = 372, 250, 92
cluster = []
for k in range(11):
    a = k / 11 * 2 * math.pi + random.uniform(-0.25, 0.25)
    d = r * math.sqrt(random.uniform(0.15, 1))
    cluster.append((cx + d * math.cos(a), cy + d * math.sin(a)))
# drop background nodes that would sit inside the cluster
nodes = [n for n in nodes if math.dist(n, (cx, cy)) > r + 26]

def knn_edges(points, k):
    edges = set()
    for i, p in enumerate(points):
        near = sorted(range(len(points)), key=lambda j: math.dist(p, points[j]))[1:k + 1]
        for j in near:
            edges.add(tuple(sorted((i, j))))
    return edges

bg_edges = knn_edges(nodes, 3)
cl_edges = [(i, j) for i in range(len(cluster)) for j in range(i + 1, len(cluster)) if random.random() < 0.72]
# a few links from the cluster into the wider network
bridges = []
for p in random.sample(cluster, 4):
    q = min(nodes, key=lambda n: math.dist(n, p))
    bridges.append((p, q))

out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" role="img" '
       'aria-label="Network diagram: a cluster of coordinated accounts highlighted in blue">',
       '<style>.e{stroke:%s}.n{fill:%s}@media (prefers-color-scheme: dark){.e{stroke:#3a3a3a}.n{fill:#ededed}}</style>'
       % (GREY_EDGE, GREY_NODE)]
for i, j in bg_edges:
    (x1, y1), (x2, y2) = nodes[i], nodes[j]
    out.append(f'<line class="e" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke-width="1.2"/>')
for (x1, y1), (x2, y2) in bridges:
    out.append(f'<line class="e" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke-width="1.2"/>')
for i, j in cl_edges:
    (x1, y1), (x2, y2) = cluster[i], cluster[j]
    out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{BLUE}" stroke-width="1.6" stroke-opacity="0.75"/>')
for x, y in nodes:
    out.append(f'<circle class="n" cx="{x:.1f}" cy="{y:.1f}" r="{random.choice([3.5, 4.5, 5.5])}"/>')
for x, y in cluster:
    out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{BLUE}"/>')
out.append("</svg>")
open(sys.argv[1], "w").write("\n".join(out) + "\n")
