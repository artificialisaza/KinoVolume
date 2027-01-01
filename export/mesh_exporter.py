"""Exports cuboid face textures as OBJ+MTL or glTF/GLB 3D models."""

import io
import os
import tempfile

import numpy as np
from PIL import Image

from export.glb_file import GlbFile
from models.time_map import TimeMap
from utils.language import tr


def _material(picture):
    """A plain glTF surface that is visible from both sides."""
    from trimesh.visual.material import PBRMaterial
    return PBRMaterial(baseColorTexture=picture, metallicFactor=0.0,
                       roughnessFactor=1.0, doubleSided=True)


def _png(picture):
    """The PNG bytes of an array or a picture file, without alpha."""
    if isinstance(picture, (str, os.PathLike)):
        with Image.open(picture) as image:
            if image.format == "PNG" and image.mode == "RGB":
                with open(picture, "rb") as file:
                    return file.read()
            picture = image.convert("RGB")
    else:
        picture = Image.fromarray(np.asarray(picture, np.uint8))
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


class MeshExporter:
    """Writes 3D cuboid meshes with per-face textures."""

    def export_obj(self, face_images, dimensions, output_path, face_paths=None):
        """Write OBJ + MTL referencing face PNGs already saved by the processor.

        face_images: dict  name→(H,W,3) uint8 numpy array
        dimensions:  dict  {"width": W, "height": H, "depth": D}
        output_path: path to .obj file
        face_paths:  dict  name→saved picture beside the .obj (default name.png)
        """
        out_dir = os.path.dirname(output_path)
        obj_name = os.path.splitext(os.path.basename(output_path))[0]
        mtl_name = f"{obj_name}.mtl"

        # Normalize scale so the longest axis = 1.0 (avoids Blender far-clip issues)
        raw_w = float(dimensions["width"])
        raw_h = float(dimensions["height"])
        raw_d = float(dimensions["depth"])
        max_dim = max(raw_w, raw_h, raw_d)
        scale = 1.0 / max_dim if max_dim > 0 else 1.0
        W = raw_w * scale
        H = raw_h * scale
        D = raw_d * scale

        face_names = ["front", "back", "top", "bottom", "left", "right"]

        # Write MTL — reference root-level PNGs (already saved by processor)
        mtl_path = os.path.join(out_dir, mtl_name)
        with open(mtl_path, "w") as f:
            for name in face_names:
                f.write(f"newmtl mat_{name}\n")
                f.write("Ka 1.0 1.0 1.0\n")
                f.write("Kd 1.0 1.0 1.0\n")
                texture = os.path.basename((face_paths or {}).get(name, f"{name}.png"))
                f.write(f"map_Kd {texture}\n\n")

        # Write OBJ
        with open(output_path, "w") as f:
            f.write(f"mtllib {mtl_name}\n\n")

            # 8 vertices (Y-up coordinate system, normalized scale)
            f.write(f"v 0 0 0\n")       # 1
            f.write(f"v {W} 0 0\n")     # 2
            f.write(f"v {W} {H} 0\n")   # 3
            f.write(f"v 0 {H} 0\n")     # 4
            f.write(f"v 0 0 {D}\n")     # 5
            f.write(f"v {W} 0 {D}\n")   # 6
            f.write(f"v {W} {H} {D}\n") # 7
            f.write(f"v 0 {H} {D}\n")   # 8
            f.write("\n")

            # UV coords (full texture per face)
            f.write("vt 0 0\n")  # 1
            f.write("vt 1 0\n")  # 2
            f.write("vt 1 1\n")  # 3
            f.write("vt 0 1\n")  # 4
            f.write("\n")

            # Faces, counter-clockwise from outside.
            # Seen from the front (-Z), +X is on the left.  The picture's
            # left edge is therefore at x = W on every face, as in Preview3D.
            f.write("usemtl mat_front\n")
            f.write("f 4/3 3/4 2/1 1/2\n\n")

            f.write("usemtl mat_back\n")
            f.write("f 7/4 8/3 5/2 6/1\n\n")

            f.write("usemtl mat_top\n")
            f.write("f 8/2 7/1 3/4 4/3\n\n")

            f.write("usemtl mat_bottom\n")
            f.write("f 1/3 2/4 6/1 5/2\n\n")

            f.write("usemtl mat_right\n")
            f.write("f 8/3 4/4 1/1 5/2\n\n")

            f.write("usemtl mat_left\n")
            f.write("f 3/4 7/3 6/2 2/1\n")

    def export_gltf(self, face_images, dimensions, output_path):
        """Write a glTF/GLB file with embedded textures using trimesh.

        output_path: path to .glb file
        """
        import trimesh

        # Normalize scale so the longest axis = 1.0
        raw_w = float(dimensions["width"])
        raw_h = float(dimensions["height"])
        raw_d = float(dimensions["depth"])
        max_dim = max(raw_w, raw_h, raw_d)
        scale = 1.0 / max_dim if max_dim > 0 else 1.0
        W = raw_w * scale
        H = raw_h * scale
        D = raw_d * scale

        face_verts = {
            "front":  [[0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0]],
            "back":   [[W, 0, D], [0, 0, D], [0, H, D], [W, H, D]],
            "top":    [[0, H, 0], [W, H, 0], [W, H, D], [0, H, D]],
            "bottom": [[0, 0, D], [W, 0, D], [W, 0, 0], [0, 0, 0]],
            "left":   [[0, 0, D], [0, 0, 0], [0, H, 0], [0, H, D]],
            "right":  [[W, 0, 0], [W, 0, D], [W, H, D], [W, H, 0]],
        }

        # Seen from the front (-Z), +X is on the left.  The picture's left edge
        # is therefore at x = W on every face, as in Preview3D.
        standard_uvs = [[0, 0], [1, 0], [1, 1], [0, 1]]
        mirrored_uvs = [[1, 0], [0, 0], [0, 1], [1, 1]]
        faces = {  # place on the box: (picture, uvs)
            "front": ("front", mirrored_uvs),
            "back": ("back", standard_uvs),
            "top": ("top", [[1, 1], [0, 1], [0, 0], [1, 0]]),
            "bottom": ("bottom", mirrored_uvs),
            "left": ("right", mirrored_uvs),
            "right": ("left", standard_uvs),
        }
        tri_faces = np.array([[2, 1, 0], [3, 2, 0]], dtype=np.int64)  # facing out

        meshes = []
        for name, corners in face_verts.items():
            verts = np.array(corners, dtype=np.float64)
            picture, uvs = faces[name]
            img_data = face_images[picture].astype(np.uint8)
            pil_img = Image.fromarray(img_data)

            material = _material(pil_img)
            visual = trimesh.visual.TextureVisuals(
                uv=np.array(uvs, dtype=np.float64), material=material
            )
            mesh = trimesh.Trimesh(
                vertices=verts,
                faces=tri_faces,
                visual=visual,
                process=False,
            )
            meshes.append(mesh)

        scene = trimesh.Scene(meshes)
        scene.export(output_path, file_type="glb")

    # ------------------------------------------------------------------
    # Slit-scan Planar cut export (textured diagonal plane)
    # ------------------------------------------------------------------

    @staticmethod
    def _build_planar_plane(texture_image, scan_direction, mask_type,
                            frame_width, frame_height, depth,
                            mask_left=0, mask_right=0,
                            mask_top=0, mask_bottom=0):
        """Build the diagonal plane geometry exactly matching Preview3D.

        Returns (verts, uvs, faces) as numpy arrays (float64 for verts).
        """
        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)

        my1 = float(mask_top)
        my2 = float(frame_height - mask_bottom)
        mx1 = float(mask_left)
        mx2 = float(frame_width - mask_right)

        # Scale depth proportionally so the plane has visible Z extent
        # (same approach as cuboid fill: ~40% of longest spatial axis)
        max_spatial = max(W, H, 1.0)
        D = max_spatial * 0.4 * D / max(D, 1)

        # Normalize scale
        max_dim = max(W, H, D)
        sc = 1.0 / max_dim if max_dim > 0 else 1.0
        Ws, Hs, Ds = W * sc, H * sc, D * sc

        if mask_type == "Vertical":
            if scan_direction in ("L→R", ""):
                start_x, end_x = mx1, mx2
            else:
                start_x, end_x = mx2, mx1

            # Mirror X to match Preview3D camera correction for YZ planes
            p0 = [(W - start_x) * sc, (H - my1) * sc, 0.0]
            p1 = [(W - end_x) * sc,   (H - my1) * sc, Ds]
            p2 = [(W - end_x) * sc,   (H - my2) * sc, Ds]
            p3 = [(W - start_x) * sc, (H - my2) * sc, 0.0]
        else:
            if scan_direction in ("T→B", ""):
                start_y, end_y = my1, my2
            else:
                start_y, end_y = my2, my1

            # The picture is mirrored, and so are the borders beside it
            x1, x2 = W - mx2, W - mx1
            p0 = [x1 * sc, (H - start_y) * sc, 0.0]
            p1 = [x2 * sc, (H - start_y) * sc, 0.0]
            p2 = [x2 * sc, (H - end_y)   * sc, Ds]
            p3 = [x1 * sc, (H - end_y)   * sc, Ds]

        # A vertical cut is mirrored by its position (above), a horizontal
        # one by its picture, as in Preview3D.
        mirrored = mask_type != "Vertical"

        # Subdivide quad into grid mesh
        n_sub = 32
        verts = []
        uvs = []
        for vi in range(n_sub + 1):
            for ui in range(n_sub + 1):
                u = ui / n_sub
                v = vi / n_sub
                pt = [(1 - u) * (1 - v) * p0[0] + u * (1 - v) * p1[0]
                      + u * v * p2[0] + (1 - u) * v * p3[0],
                      (1 - u) * (1 - v) * p0[1] + u * (1 - v) * p1[1]
                      + u * v * p2[1] + (1 - u) * v * p3[1],
                      (1 - u) * (1 - v) * p0[2] + u * (1 - v) * p1[2]
                      + u * v * p2[2] + (1 - u) * v * p3[2]]
                verts.append(pt)
                uvs.append([1.0 - u if mirrored else u, 1.0 - v])

        verts = np.array(verts, dtype=np.float64)
        uvs = np.array(uvs, dtype=np.float64)

        faces = []
        for vi in range(n_sub):
            for ui in range(n_sub):
                i0 = vi * (n_sub + 1) + ui
                i1 = i0 + 1
                i2 = i0 + (n_sub + 1) + 1
                i3 = i0 + (n_sub + 1)
                faces.append([i0, i1, i2])
                faces.append([i0, i2, i3])
        faces = np.array(faces, dtype=np.int64)

        return verts, uvs, faces

    def export_slitscan_planar_obj(self, texture_image, scan_direction,
                                   mask_type, frame_width, frame_height,
                                   depth, output_path,
                                   mask_left=0, mask_right=0,
                                   mask_top=0, mask_bottom=0):
        """Write slitscan planar cut plane as OBJ + MTL."""
        out_dir = os.path.dirname(output_path)
        obj_name = os.path.splitext(os.path.basename(output_path))[0]
        mtl_name = f"{obj_name}.mtl"

        tex_name = f"{obj_name}.png"
        Image.fromarray(texture_image.astype(np.uint8)).save(
            os.path.join(out_dir, tex_name))

        verts, uvs, faces = self._build_planar_plane(
            texture_image, scan_direction, mask_type,
            frame_width, frame_height, depth,
            mask_left, mask_right, mask_top, mask_bottom,
        )

        # Write MTL
        with open(os.path.join(out_dir, mtl_name), "w") as f:
            f.write("newmtl mat_plane\n")
            f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
            f.write(f"map_Kd {tex_name}\n")

        # Write OBJ
        with open(output_path, "w") as f:
            f.write(f"mtllib {mtl_name}\n\n")
            for v in verts:
                f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
            f.write("\n")
            for uv in uvs:
                f.write(f"vt {uv[0]:.6f} {uv[1]:.6f}\n")
            f.write("\n")
            f.write("usemtl mat_plane\n")
            for tri in faces:
                a, b, c = tri[0] + 1, tri[1] + 1, tri[2] + 1
                f.write(f"f {a}/{a} {b}/{b} {c}/{c}\n")

    def export_slitscan_planar_gltf(self, texture_image, scan_direction,
                                    mask_type, frame_width, frame_height,
                                    depth, output_path,
                                    mask_left=0, mask_right=0,
                                    mask_top=0, mask_bottom=0):
        """Write slitscan planar cut plane as glTF/GLB."""
        import trimesh

        verts, uvs, faces = self._build_planar_plane(
            texture_image, scan_direction, mask_type,
            frame_width, frame_height, depth,
            mask_left, mask_right, mask_top, mask_bottom,
        )

        pil_img = Image.fromarray(texture_image.astype(np.uint8))
        mat = _material(pil_img)
        vis = trimesh.visual.TextureVisuals(uv=uvs, material=mat)
        mesh = trimesh.Trimesh(vertices=verts, faces=faces,
                               visual=vis, process=False)

        scene = trimesh.Scene([mesh])
        scene.export(output_path, file_type="glb")

    # ------------------------------------------------------------------
    # Cylinder export
    # ------------------------------------------------------------------

    def export_cylinder_obj(self, face_images, dimensions, output_path):
        """Write cylinder OBJ + MTL with surface and cap textures.

        face_images: dict with "surface", "cap_front", "cap_back" → (H,W,3) arrays
        dimensions:  dict with "radius", "depth", "circumference"
        """
        out_dir = os.path.dirname(output_path)
        obj_name = os.path.splitext(os.path.basename(output_path))[0]
        mtl_name = f"{obj_name}.mtl"

        radius = float(dimensions["radius"])
        depth = float(dimensions["depth"])
        circumference = int(dimensions["circumference"])

        # Normalize scale
        max_dim = max(radius * 2, depth)
        scale = 1.0 / max_dim if max_dim > 0 else 1.0
        R = radius * scale
        D = depth * scale
        diameter = R * 2

        n_seg = min(circumference, 128)  # cap segments for reasonable OBJ size
        thetas = np.linspace(0, 2 * np.pi, n_seg, endpoint=False)

        # Save texture images
        fmt = "png"
        for name, img in face_images.items():
            img_path = os.path.join(out_dir, f"{name}.{fmt}")
            Image.fromarray(img.astype(np.uint8)).save(img_path)

        # Write MTL
        mtl_path = os.path.join(out_dir, mtl_name)
        with open(mtl_path, "w") as f:
            for name in ["surface", "cap_front", "cap_back"]:
                f.write(f"newmtl mat_{name}\n")
                f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
                f.write(f"map_Kd {name}.{fmt}\n\n")

        # Write OBJ
        with open(output_path, "w") as f:
            f.write(f"mtllib {mtl_name}\n\n")

            # --- Surface vertices ---
            # Two rings: front (z=0) and back (z=D), n_seg+1 verts each (seam duplicate)
            for i in range(n_seg + 1):
                theta = thetas[i % n_seg]
                x = R + R * np.cos(theta)
                y = R + R * np.sin(theta)
                f.write(f"v {x:.6f} {y:.6f} 0\n")
            for i in range(n_seg + 1):
                theta = thetas[i % n_seg]
                x = R + R * np.cos(theta)
                y = R + R * np.sin(theta)
                f.write(f"v {x:.6f} {y:.6f} {D:.6f}\n")
            # surface verts: 1..(n_seg+1) front, (n_seg+2)..(2*(n_seg+1)) back

            # --- Cap center vertices ---
            cap_front_center_idx = 2 * (n_seg + 1) + 1  # 1-based
            f.write(f"v {R:.6f} {R:.6f} 0\n")
            cap_back_center_idx = cap_front_center_idx + 1
            f.write(f"v {R:.6f} {R:.6f} {D:.6f}\n")
            f.write("\n")

            # --- Surface UVs ---
            for i in range(n_seg + 1):
                # Match Preview3D: rotate tube texture 180° around cylinder
                u = ((i / n_seg) + 0.5) % 1.0
                f.write(f"vt {u:.6f} 1\n")  # front ring
            for i in range(n_seg + 1):
                u = ((i / n_seg) + 0.5) % 1.0
                f.write(f"vt {u:.6f} 0\n")  # back ring
            # surface UVs: 1..(n_seg+1) front, (n_seg+2)..(2*(n_seg+1)) back

            # --- Cap UVs (map perimeter + center) ---
            cap_uv_start = 2 * (n_seg + 1) + 1
            for i in range(n_seg):
                theta = thetas[i]
                # Match Preview3D cap horizontal mirror (np.fliplr)
                cu = 0.5 - 0.5 * np.cos(theta)
                cv = 0.5 + 0.5 * np.sin(theta)
                f.write(f"vt {cu:.6f} {cv:.6f}\n")
            cap_center_uv = cap_uv_start + n_seg
            f.write("vt 0.5 0.5\n")  # center UV
            f.write("\n")

            # --- Surface faces ---
            f.write("usemtl mat_surface\n")
            for i in range(n_seg):
                v_f0 = i + 1
                v_f1 = i + 2
                v_b0 = (n_seg + 1) + i + 1
                v_b1 = (n_seg + 1) + i + 2
                t_f0 = i + 1
                t_f1 = i + 2
                t_b0 = (n_seg + 1) + i + 1
                t_b1 = (n_seg + 1) + i + 2
                f.write(f"f {v_f0}/{t_f0} {v_f1}/{t_f1} {v_b1}/{t_b1} {v_b0}/{t_b0}\n")
            f.write("\n")

            # --- Front cap faces (z=0) ---
            f.write("usemtl mat_cap_front\n")
            for i in range(n_seg):
                v0 = i + 1  # perimeter vertex
                v1 = (i + 1) % n_seg + 1
                t0 = cap_uv_start + i
                t1 = cap_uv_start + (i + 1) % n_seg
                f.write(f"f {cap_front_center_idx}/{cap_center_uv} {v1}/{t1} {v0}/{t0}\n")
            f.write("\n")

            # --- Back cap faces (z=D) ---
            f.write("usemtl mat_cap_back\n")
            for i in range(n_seg):
                v0 = (n_seg + 1) + i + 1
                v1 = (n_seg + 1) + (i + 1) % n_seg + 1
                t0 = cap_uv_start + i
                t1 = cap_uv_start + (i + 1) % n_seg
                f.write(f"f {cap_back_center_idx}/{cap_center_uv} {v0}/{t0} {v1}/{t1}\n")

    def export_cylinder_gltf(self, face_images, dimensions, output_path):
        """Write cylinder glTF/GLB with embedded surface + cap textures."""
        import trimesh

        radius = float(dimensions["radius"])
        depth = float(dimensions["depth"])
        circumference = int(dimensions["circumference"])

        max_dim = max(radius * 2, depth)
        scale = 1.0 / max_dim if max_dim > 0 else 1.0
        R = radius * scale
        D = depth * scale

        n_seg = min(circumference, 128)
        thetas = np.linspace(0, 2 * np.pi, n_seg, endpoint=False)

        meshes = []

        # --- Surface mesh ---
        n_ring = n_seg + 1  # duplicate first vertex for UV seam
        verts = np.zeros((n_ring * 2, 3), dtype=np.float64)
        uvs = np.zeros((n_ring * 2, 2), dtype=np.float64)
        for i in range(n_ring):
            theta = thetas[i % n_seg]
            x = R + R * np.cos(theta)
            y = R + R * np.sin(theta)
            # Match Preview3D: rotate tube texture 180° around cylinder
            u = ((i / n_seg) + 0.5) % 1.0
            verts[i] = [x, y, 0]
            uvs[i] = [u, 1.0]
            verts[n_ring + i] = [x, y, D]
            uvs[n_ring + i] = [u, 0.0]

        tri_faces = []
        for i in range(n_seg):
            v0, v1 = i, i + 1
            v2, v3 = n_ring + i, n_ring + i + 1
            tri_faces.append([v0, v1, v3])
            tri_faces.append([v0, v3, v2])
        tri_faces = np.array(tri_faces, dtype=np.int64)

        surface_pil = Image.fromarray(face_images["surface"].astype(np.uint8))
        material = _material(surface_pil)
        visual = trimesh.visual.TextureVisuals(uv=uvs, material=material)
        mesh = trimesh.Trimesh(vertices=verts, faces=tri_faces, visual=visual, process=False)
        meshes.append(mesh)

        # --- Cap meshes ---
        for cap_name, z_pos in [("cap_front", 0.0), ("cap_back", D)]:
            cap_verts = np.zeros((n_seg + 1, 3), dtype=np.float64)
            cap_uvs = np.zeros((n_seg + 1, 2), dtype=np.float64)
            # Center vertex
            cap_verts[0] = [R, R, z_pos]
            cap_uvs[0] = [0.5, 0.5]
            for i in range(n_seg):
                theta = thetas[i]
                cap_verts[i + 1] = [R + R * np.cos(theta), R + R * np.sin(theta), z_pos]
                # Match Preview3D cap horizontal mirror (np.fliplr)
                cap_uvs[i + 1] = [0.5 - 0.5 * np.cos(theta), 0.5 + 0.5 * np.sin(theta)]

            cap_faces = []
            for i in range(n_seg):
                next_i = (i + 1) % n_seg
                if cap_name == "cap_front":
                    cap_faces.append([0, next_i + 1, i + 1])
                else:
                    cap_faces.append([0, i + 1, next_i + 1])
            cap_faces = np.array(cap_faces, dtype=np.int64)

            cap_pil = Image.fromarray(face_images[cap_name].astype(np.uint8))
            cap_mat = _material(cap_pil)
            cap_vis = trimesh.visual.TextureVisuals(uv=cap_uvs, material=cap_mat)
            cap_mesh = trimesh.Trimesh(vertices=cap_verts, faces=cap_faces,
                                        visual=cap_vis, process=False)
            meshes.append(cap_mesh)

        scene = trimesh.Scene(meshes)
        scene.export(output_path, file_type="glb")

    # ------------------------------------------------------------------
    # Orthogonal export (two crossing planes)
    # ------------------------------------------------------------------

    def export_orthogonal_obj(self, v_image, h_image, slit_pos, ortho_pos,
                              frame_width, frame_height, depth, output_path,
                              display_frames=None, time_map=None, frame_files=None,
                              progress=lambda done, total: None):
        """Write crossing planes (and optional whole frames) as OBJ + MTL.

        display_frames: mapping of source frame to picture, read one at a time
        time_map:       TimeMap of the volume
        frame_files:    source frame to the name of its picture, relative to the
                        .obj; pictures that aren't named are written beside it
        """
        out_dir = os.path.dirname(output_path)
        obj_name = os.path.splitext(os.path.basename(output_path))[0]
        mtl_name = f"{obj_name}.mtl"

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)

        max_dim = max(W, H, D)
        sc = 1.0 / max_dim if max_dim > 0 else 1.0

        time_map = time_map or TimeMap(layers=int(depth))

        # Save textures used by materials
        Image.fromarray(v_image.astype(np.uint8)).save(os.path.join(out_dir, "vertical.png"))
        Image.fromarray(h_image.astype(np.uint8)).save(os.path.join(out_dir, "horizontal.png"))

        display_items = []
        if display_frames:
            for done, idx in enumerate(sorted(display_frames)):
                progress(done, len(display_frames))
                tex_name = (frame_files or {}).get(idx)
                if tex_name is None:
                    tex_name = f"display_frame_{idx:06d}.png"
                    Image.fromarray(np.asarray(display_frames[idx], np.uint8)).save(
                        os.path.join(out_dir, tex_name))
                display_items.append((idx, tex_name))

        # Write MTL
        with open(os.path.join(out_dir, mtl_name), "w") as f:
            f.write("newmtl mat_vertical\n")
            f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
            f.write("map_Kd vertical.png\n\n")

            f.write("newmtl mat_horizontal\n")
            f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
            f.write("map_Kd horizontal.png\n\n")

            for idx, tex_name in display_items:
                f.write(f"newmtl mat_display_{idx:06d}\n")
                f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
                f.write(f"map_Kd {tex_name}\n\n")

        # Mirrored, like the frames and the horizontal plane that it crosses
        vx = (W - float(slit_pos)) * sc
        hy = (H - float(ortho_pos)) * sc
        Ws, Hs, Ds = W * sc, H * sc, D * sc

        quads = [
            {
                "material": "mat_vertical",
                "verts": [
                    [vx, 0.0, 0.0], [vx, 0.0, Ds], [vx, Hs, Ds], [vx, Hs, 0.0],
                ],
                "uvs": [
                    [0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0],
                ],
            },
            {
                "material": "mat_horizontal",
                "verts": [
                    [0.0, hy, 0.0], [Ws, hy, 0.0], [Ws, hy, Ds], [0.0, hy, Ds],
                ],
                "uvs": [
                    # mirrored on X, like the display frames and Preview3D
                    [1.0, 1.0], [0.0, 1.0], [0.0, 0.0], [1.0, 0.0],
                ],
            },
        ]

        for idx, _tex_name in display_items:
            z = time_map.position_of(idx, Ds)
            quads.append(
                {
                    "material": f"mat_display_{idx:06d}",
                    "verts": [
                        [0.0, 0.0, z], [Ws, 0.0, z], [Ws, Hs, z], [0.0, Hs, z],
                    ],
                    # mirrored on X, like Preview3D
                    "uvs": [
                        [1.0, 0.0], [0.0, 0.0], [0.0, 1.0], [1.0, 1.0],
                    ],
                }
            )

        with open(output_path, "w") as f:
            f.write(f"mtllib {mtl_name}\n\n")

            for quad in quads:
                for vx_, vy_, vz_ in quad["verts"]:
                    f.write(f"v {vx_:.6f} {vy_:.6f} {vz_:.6f}\n")

            f.write("\n")
            for quad in quads:
                for u, v in quad["uvs"]:
                    f.write(f"vt {u:.6f} {v:.6f}\n")

            f.write("\n")
            for i, quad in enumerate(quads):
                v0 = i * 4 + 1
                t0 = i * 4 + 1
                f.write(f"usemtl {quad['material']}\n")
                f.write(
                    f"f {v0}/{t0} {v0+1}/{t0+1} {v0+2}/{t0+2} {v0+3}/{t0+3}\n\n"
                )

    def export_orthogonal_gltf(self, v_image, h_image, slit_pos, ortho_pos,
                               frame_width, frame_height, depth, output_path,
                               display_frames=None, time_map=None,
                               progress=lambda done, total: None):
        """Write crossing planes (and optional whole frames) as glTF/GLB.

        display_frames: mapping of source frame to picture (array or file),
                        written one at a time
        """
        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)

        max_dim = max(W, H, D)
        sc = 1.0 / max_dim if max_dim > 0 else 1.0

        time_map = time_map or TimeMap(layers=int(depth))

        # Mirrored, like the frames and the horizontal plane that it crosses
        vx = (W - float(slit_pos)) * sc
        hy = (H - float(ortho_pos)) * sc
        Ws, Hs, Ds = W * sc, H * sc, D * sc

        # Texture v is measured from the top of the picture here
        planes = [
            ("vertical", v_image,
             [[vx, 0, 0], [vx, 0, Ds], [vx, Hs, Ds], [vx, Hs, 0]],
             [[0, 1], [1, 1], [1, 0], [0, 0]]),
            ("horizontal", h_image,
             [[0, hy, 0], [Ws, hy, 0], [Ws, hy, Ds], [0, hy, Ds]],
             # mirrored on X, like the display frames and Preview3D
             [[1, 0], [0, 0], [0, 1], [1, 1]]),
        ]
        for idx in sorted(display_frames or {}):
            z = time_map.position_of(idx, Ds)
            planes.append((f"frame_{idx:06d}", display_frames[idx],
                           [[0, 0, z], [Ws, 0, z], [Ws, Hs, z], [0, Hs, z]],
                           [[1, 1], [0, 1], [0, 0], [1, 0]]))

        folder = os.path.dirname(os.path.abspath(output_path))
        with tempfile.TemporaryDirectory(prefix=".kinovolume_", dir=folder) as partial, \
                GlbFile(partial) as glb:
            for done, (name, picture, corners, coordinates) in enumerate(planes):
                progress(done, len(planes))
                texture = glb.add_picture(name, _png(picture))
                shape = glb.add_shape(corners, coordinates, [0, 1, 2, 0, 2, 3])
                glb.add_node(name, shape, {
                    "name": name, "doubleSided": True, "alphaMode": "OPAQUE",
                    "pbrMetallicRoughness": {
                        "baseColorTexture": {"index": texture},
                        "metallicFactor": 0.0, "roughnessFactor": 1.0}})
            progress(len(planes), len(planes))
            glb.save(output_path)

    # ------------------------------------------------------------------
    # Slit-tear export (textured curtain meshes)
    # ------------------------------------------------------------------

    @staticmethod
    def _build_slittear_lines(full_image, rasterized_lines, pixel_counts):
        """Extract per-line textures and sampled points exactly like Preview3D."""
        lines = []
        row_offset = 0
        total_rows = full_image.shape[0]

        for line_idx, pixels in enumerate(rasterized_lines):
            n = len(pixels)
            count = pixel_counts[line_idx] if line_idx < len(pixel_counts) else n

            if n < 2 or count <= 0:
                row_offset += max(0, count) + (1 if line_idx > 0 else 0)
                continue

            sep = 1 if line_idx > 0 else 0
            start_row = row_offset + sep
            end_row = min(total_rows, start_row + count)
            row_offset = end_row

            if end_row <= start_row:
                continue

            line_texture = full_image[start_row:end_row, :, :]

            # Subsample long lines for performance (same as Preview3D)
            step = max(1, n // 500)
            sampled_indices = list(range(0, n, step))
            if sampled_indices[-1] != n - 1:
                sampled_indices.append(n - 1)

            sampled = [(idx, pixels[idx][0], pixels[idx][1]) for idx in sampled_indices]
            lines.append((line_idx, line_texture, sampled, n))

        return lines

    def export_slittear_obj(self, full_image, rasterized_lines, pixel_counts,
                            depth, frame_width, frame_height, output_path):
        """Write slit-tear curtain meshes as OBJ + MTL."""
        out_dir = os.path.dirname(output_path)
        obj_name = os.path.splitext(os.path.basename(output_path))[0]
        mtl_name = f"{obj_name}.mtl"

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)

        max_dim = max(W, H, D)
        sc = 1.0 / max_dim if max_dim > 0 else 1.0
        Ws, Hs, Ds = W * sc, H * sc, D * sc

        lines = self._build_slittear_lines(full_image, rasterized_lines, pixel_counts)
        if not lines:
            raise ValueError(tr("No valid slit-tear line geometry to export"))

        # Save per-line textures + MTL
        with open(os.path.join(out_dir, mtl_name), "w") as f:
            for line_idx, line_tex, _sampled, _n in lines:
                tex_name = f"slittear_line_{line_idx:03d}.png"
                Image.fromarray(line_tex.astype(np.uint8)).save(os.path.join(out_dir, tex_name))
                f.write(f"newmtl mat_line_{line_idx:03d}\n")
                f.write("Ka 1.0 1.0 1.0\nKd 1.0 1.0 1.0\n")
                f.write(f"map_Kd {tex_name}\n\n")

        with open(output_path, "w") as f:
            f.write(f"mtllib {mtl_name}\n\n")

            vert_base = 1
            uv_base = 1

            for line_idx, _line_tex, sampled, n in lines:
                ns = len(sampled)
                if ns < 2:
                    continue

                # Vertices + UVs
                for idx, px, py in sampled:
                    x = float(px) * sc
                    y = (H - float(py)) * sc
                    v_coord = 1.0 - idx / max(1, n - 1)
                    f.write(f"v {x:.6f} {y:.6f} 0.000000\n")
                    f.write(f"v {x:.6f} {y:.6f} {Ds:.6f}\n")
                    f.write(f"vt 0.000000 {v_coord:.6f}\n")
                    f.write(f"vt 1.000000 {v_coord:.6f}\n")

                f.write("\n")
                f.write(f"usemtl mat_line_{line_idx:03d}\n")

                for j in range(ns - 1):
                    # Vertex indices (two rows interleaved per sampled point)
                    a = vert_base + j * 2
                    b = vert_base + (j + 1) * 2
                    c = vert_base + (j + 1) * 2 + 1
                    d = vert_base + j * 2 + 1

                    ua = uv_base + j * 2
                    ub = uv_base + (j + 1) * 2
                    uc = uv_base + (j + 1) * 2 + 1
                    ud = uv_base + j * 2 + 1

                    f.write(f"f {a}/{ua} {b}/{ub} {c}/{uc}\n")
                    f.write(f"f {a}/{ua} {c}/{uc} {d}/{ud}\n")

                f.write("\n")
                vert_base += ns * 2
                uv_base += ns * 2

    def export_slittear_gltf(self, full_image, rasterized_lines, pixel_counts,
                             depth, frame_width, frame_height, output_path):
        """Write slit-tear curtain meshes as glTF/GLB."""
        import trimesh

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)

        max_dim = max(W, H, D)
        sc = 1.0 / max_dim if max_dim > 0 else 1.0
        Ds = D * sc

        lines = self._build_slittear_lines(full_image, rasterized_lines, pixel_counts)
        if not lines:
            raise ValueError(tr("No valid slit-tear line geometry to export"))

        meshes = []
        for _line_idx, line_tex, sampled, n in lines:
            ns = len(sampled)
            if ns < 2:
                continue

            verts = np.zeros((ns * 2, 3), dtype=np.float64)
            uvs = np.zeros((ns * 2, 2), dtype=np.float64)
            for j, (idx, px, py) in enumerate(sampled):
                x = float(px) * sc
                y = (H - float(py)) * sc
                v_coord = 1.0 - idx / max(1, n - 1)

                verts[j * 2] = [x, y, 0.0]
                verts[j * 2 + 1] = [x, y, Ds]
                uvs[j * 2] = [0.0, v_coord]
                uvs[j * 2 + 1] = [1.0, v_coord]

            faces = []
            for j in range(ns - 1):
                a = j * 2
                b = (j + 1) * 2
                c = (j + 1) * 2 + 1
                d = j * 2 + 1
                faces.append([a, b, c])
                faces.append([a, c, d])

            faces = np.array(faces, dtype=np.int64)
            pil_img = Image.fromarray(line_tex.astype(np.uint8))
            mat = _material(pil_img)
            vis = trimesh.visual.TextureVisuals(uv=uvs, material=mat)
            meshes.append(
                trimesh.Trimesh(vertices=verts, faces=faces, visual=vis, process=False)
            )

        if not meshes:
            raise ValueError(tr("No valid slit-tear meshes to export"))

        scene = trimesh.Scene(meshes)
        scene.export(output_path, file_type="glb")
