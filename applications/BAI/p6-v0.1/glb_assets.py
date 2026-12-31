"""Bounded, self-contained GLB 2.0 profile for local room uploads."""
import json
import struct


# Extensions handled by the bundled loader without external decoders or assets.
SUPPORTED_EXTENSIONS = frozenset("""
EXT_texture_webp KHR_lights_punctual KHR_mesh_quantization KHR_texture_transform
KHR_materials_unlit KHR_materials_clearcoat KHR_materials_dispersion KHR_materials_ior
KHR_materials_specular KHR_materials_transmission KHR_materials_iridescence
KHR_materials_volume KHR_materials_sheen KHR_materials_emissive_strength
KHR_materials_anisotropy
""".split())


def check_extensions(names):
    unsupported = set(names) - SUPPORTED_EXTENSIONS
    if unsupported:
        raise ValueError("GLB 使用尚未支援的擴充：" + ", ".join(sorted(unsupported)))


def features(raw):
    size=len(raw)
    if size<32 or struct.unpack_from("<4sII",raw)!=(b"glTF",2,size):
        raise ValueError("僅接受自包含的 GLB 2.0。")
    length,kind=struct.unpack_from("<I4s",raw,12)
    if kind!=b"JSON" or not 0<length<=min(size-20,1024*1024) or length%4:
        raise ValueError("GLB 的 JSON 區塊不安全或無效。")
    model=json.loads(raw[20:20+length])
    if not isinstance(model,dict) or model.get("asset",{}).get("version")!="2.0":
        raise ValueError("無效的 GLB 資產。")
    if length+20<size:
        if length+28>size:
            raise ValueError("GLB 的 BIN 區塊不完整。")
        bin_length,bin_type=struct.unpack_from("<I4s",raw,length+20)
        if bin_type!=b"BIN\x00" or length+28+bin_length!=size:
            raise ValueError("GLB 的 BIN 區塊無效。")
    check_extensions(model.get("extensionsRequired", []))
    todo=[model]
    while todo:
        value=todo.pop()
        if isinstance(value,dict):
            if any(key.lower()=="uri" for key in value):
                raise ValueError("GLB 不可參照外部檔案或使用 URI。")
            check_extensions(value.get("extensions", {}))
            todo.extend(value.values())
        elif isinstance(value,list):
            todo.extend(value)
    limits={"nodes":250,"meshes":160,"accessors":1400,"images":12,"animations":30,"bufferViews":1400}
    for key, cap in limits.items():
        entries = model.get(key, [])
        if not isinstance(entries, list):
            raise ValueError(f"GLB 的 {key} 欄位無效。")
        if len(entries) > cap:
            raise ValueError(f"GLB 的 {key} 有 {len(entries)} 項，最多允許 {cap} 項。")
    if not model.get("meshes") or not model.get("scenes"):
        raise ValueError("GLB 缺少可顯示的場景或幾何。")
    if any(not isinstance(acc,dict) or type(acc.get("count")) is not int
           or not 0<acc["count"]<=350000 for acc in model.get("accessors",[])):
        raise ValueError("GLB 存取器無效或過大。")
    if any(img.get("mimeType") not in ("image/png","image/jpeg","image/webp") or "bufferView" not in img
           for img in model.get("images",[])):
        raise ValueError("僅允許內嵌 PNG、JPEG 或 WebP 紋理。")
    nodes=model.get("nodes",[])
    visited=set()
    def walk(n,chain):
        if type(n) is not int or not 0<=n<len(nodes) or n in chain:
            raise ValueError("GLB 節點階層無效。")
        if n in visited:
            return
        for child in nodes[n].get("children",[]):
            walk(child,chain|{n})
        visited.add(n)
    for index in range(len(nodes)):
        walk(index,set())
    return {"skeletons":len(model.get("skins",[])),"clips":len(model.get("animations",[])),
            "morph_targets":sum(len(primitive.get("targets",[])) for mesh in model["meshes"]
                                for primitive in mesh.get("primitives",[]))}
