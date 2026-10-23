"""Aggregate independent collision traversals before applying global hit policy."""

from panda3d.core import CollisionHandlerQueue, Point3


class MapPickQueue:
    """A queue facade: Panda clears its handler on *every* traverse call."""

    def __init__(self, ray_path):
        self.handler = CollisionHandlerQueue()
        self.ray_path = ray_path
        self.entries = []

    def clearEntries(self):
        self.entries.clear()
        self.handler.clearEntries()

    def collect(self):
        for index in range(self.handler.getNumEntries()):
            entry = self.handler.getEntry(index)
            picker = entry.getIntoNodePath()
            if picker.hasPythonTag("field-pick-size"):
                size = picker.getPythonTag("field-pick-size")
                ray = self.ray_path.node().getSolid(0)
                origin = picker.getRelativePoint(self.ray_path, ray.getOrigin())
                direction = picker.getRelativeVector(self.ray_path, ray.getDirection())
                o = [origin[i] / size[i] for i in range(3)]
                d = [direction[i] / size[i] for i in range(3)]
                a = sum(v * v for v in d)
                b = sum(o[i] * d[i] for i in range(3))
                c = sum(v * v for v in o) - 1
                discriminant = b * b - a * c
                if a == 0 or discriminant < 0:
                    continue
                roots = ((-b - discriminant ** 0.5) / a,
                         (-b + discriminant ** 0.5) / a)
                hits = [t for t in roots if t >= 0]
                if not hits:
                    continue
                entry.setSurfacePoint(Point3(origin + direction * min(hits)))
            self.entries.append(entry)

    def sortEntries(self):
        origin = self.ray_path.node().getSolid(0).getOrigin()
        self.entries.sort(
            key=lambda entry: (entry.getSurfacePoint(self.ray_path) - origin).lengthSquared()
        )

    def getNumEntries(self):
        return len(self.entries)

    def getEntry(self, index):
        return self.entries[index]
