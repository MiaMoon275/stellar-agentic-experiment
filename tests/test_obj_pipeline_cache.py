import tempfile
import unittest
from pathlib import Path

from panda3d.core import NodePath, Texture

from game.obj_pipeline import load_obj_model


class _TextureLoader:
    def __init__(self) -> None:
        self.calls = 0

    def loadTexture(self, _filename):
        self.calls += 1
        return Texture("cached-test-texture")


class ObjPipelineCacheTests(unittest.TestCase):
    def test_reuses_parsed_geometry_and_texture_for_same_resources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_path = root / "triangle.obj"
            texture_path = root / "triangle.png"
            model_path.write_text(
                "v 0 0 0\nv 1 0 0\nv 0 1 0\n"
                "vt 0 0\nvt 1 0\nvt 0 1\n"
                "f 1/1 2/2 3/3\n",
                encoding="utf-8",
            )
            texture_path.write_bytes(b"placeholder")
            loader = _TextureLoader()
            scene = NodePath("scene")

            first, _, _ = load_obj_model(
                loader, scene, model_path, "first", texture_path
            )
            second, _, _ = load_obj_model(
                loader, scene, model_path, "second", texture_path
            )

            first_geometry = first.find("**/+GeomNode")
            second_geometry = second.find("**/+GeomNode")
            self.assertFalse(first_geometry.isEmpty())
            self.assertEqual(first_geometry.node(), second_geometry.node())
            self.assertEqual(loader.calls, 1)
            self.assertEqual(first.getName(), "first")
            self.assertEqual(second.getName(), "second")


if __name__ == "__main__":
    unittest.main()
