import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def get_world_vertices(obj):
    """Get evaluated mesh vertices in world coordinates."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()

    try:
        return [
            evaluated.matrix_world @ v.co
            for v in mesh.vertices
        ]
    finally:
        evaluated.to_mesh_clear()


def create_world_bvh(obj):
    """Create a ray-casting acceleration structure."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()

    try:
        vertices = [
            evaluated.matrix_world @ v.co
            for v in mesh.vertices
        ]

        polygons = [
            tuple(p.vertices)
            for p in mesh.polygons
        ]

        return BVHTree.FromPolygons(vertices, polygons)
    finally:
        evaluated.to_mesh_clear()


def align_to_support(obj, support, clearance=0.0001):
    """
    Move an object vertically until it contacts
    its supporting surface.

    Preserves horizontal position, rotation,
    scale, geometry, and materials.
    """
    bpy.context.view_layer.update()

    vertices = get_world_vertices(obj)
    support_vertices = get_world_vertices(support)

    if not vertices or not support_vertices:
        return False

    bvh = create_world_bvh(support)

    support_top = max(v.z for v in support_vertices)
    object_top = max(v.z for v in vertices)

    ray_start_z = max(support_top, object_top) + 1.0

    offsets = []

    for vertex in vertices:
        origin = Vector((
            vertex.x,
            vertex.y,
            ray_start_z
        ))

        hit, normal, index, distance = bvh.ray_cast(
            origin,
            Vector((0, 0, -1))
        )

        if hit is not None:
            offsets.append(hit.z - vertex.z)

    if not offsets:
        print(
            f"[SUPPORT] No vertical overlap between "
            f"{obj.name} and {support.name}"
        )
        return False

    # Highest required displacement prevents sampled
    # vertices from penetrating the supporting surface.
    displacement = max(offsets) + clearance

    matrix = obj.matrix_world.copy()
    matrix.translation.z += displacement
    obj.matrix_world = matrix

    bpy.context.view_layer.update()

    print(
        f"[SUPPORT] {obj.name} -> {support.name}: "
        f"Moved Z by {displacement:.6f}"
    )

    return True


def align_support_hierarchy(support_map):
    """
    Align supporting objects before supported objects.

    support_map example:
        {
            "Plate": "Table",
            "Apple": "Plate",
            "Pear": "Apple"
        }
    """
    completed = set()
    visiting = set()

    def process(object_name):
        if object_name in completed:
            return

        if object_name in visiting:
            raise ValueError(
                f"Circular support relationship: {object_name}"
            )

        visiting.add(object_name)

        support_name = support_map.get(object_name)

        if support_name is not None:

            # Align the supporting object first.
            if support_name in support_map:
                process(support_name)

            obj = bpy.data.objects.get(object_name)
            support = bpy.data.objects.get(support_name)

            if obj is None or support is None:
                raise ValueError(
                    f"Missing object: "
                    f"{object_name} or {support_name}"
                )

            if obj.type != "MESH" or support.type != "MESH":
                raise TypeError(
                    "Support alignment requires mesh objects"
                )

            if not align_to_support(obj, support):
                raise RuntimeError(
                    f"Could not align {object_name}"
                )

        visiting.remove(object_name)
        completed.add(object_name)

    for object_name in support_map:
        process(object_name)
