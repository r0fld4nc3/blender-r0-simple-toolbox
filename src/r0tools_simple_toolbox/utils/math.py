from mathutils import Vector


def selection_frame(bm):
    """
    Return (normal, tanget, median) of the selection in object local space.
    tangent may be None. Returns None when nothing is selected.
    """
    bm.normal_update()

    sel_verts = [v for v in bm.verts if v.select]
    if not sel_verts:
        return None

    sel_edges = [e for e in bm.edges if e.select]
    sel_faces = [f for f in bm.faces if f.select]
    median = sum((v.co for v in sel_verts), Vector()) / len(sel_verts)

    normal = Vector()
    if sel_faces:
        # Area weighted average of face normals
        for f in sel_faces:
            normal += f.normal * f.calc_area()
    else:
        # Outward hint from the vertex normals, used to pick the sign
        hint = sum((v.normal for v in sel_verts), Vector())
        if len(sel_verts) >= 3:
            # Best fit plane through the selected verts
            pts = np.array([v.co for v in sel_verts])
            _u, s, vt = np.linalg.svd(pts - pts.mean(axis=0))
            if s[1] > 1e-6:  # Not collinear
                normal = Vector(vt[2])
                if hint.length > 1e-8 and normal.dot(hint) < 0.0:
                    normal.negate()

        if normal.length < 1e-8:
            # One vertex, one edge or collinear verts
            for e in sel_edges:
                for f in e.link_faces:
                    normal += f.normal
            if normal.length < 1e-8:
                normal = hint

    if normal.length < 1e-8:
        return None

    normal.normalize()

    # Tanget: longest selected edge, flattened onto the selection plane
    tangent = None
    if sel_edges:
        longest = max(sel_edges, key=lambda e: e.calc_length())
        t = longest.verts[1].co - longest.verts[0].co
        t -= t.project(normal)
        if t.length > 1e-8:
            tanget = t.normalized()

    return normal, tangent, median
