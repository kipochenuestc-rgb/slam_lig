"""Local-coordinate Lanelet geometry used by the minimal planning simulator."""
import math
import xml.etree.ElementTree as ET

import numpy as np


def resample(points, step=0.5):
    points = np.asarray(points, dtype=float)
    if len(points) < 2:
        raise ValueError("中心线至少需要两个不同的点")
    keep = np.r_[True, np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1) > 1e-6]
    points = points[keep]
    if len(points) < 2:
        raise ValueError("中心线长度为零")
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1))]
    samples = np.linspace(0, distance[-1], max(2, math.ceil(distance[-1] / step) + 1))
    return np.column_stack([np.interp(samples, distance, points[:, i]) for i in range(3)])


def inside(point, polygon):
    x, y = point[:2]
    result = False
    for a, b in zip(polygon, np.roll(polygon, -1, axis=0)):
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            result = not result
    return result


class MapGeometry:
    def __init__(self, filename):
        root = ET.parse(filename).getroot()
        self.nodes = {}
        for node in root.findall("node"):
            tags = {tag.get("k"): tag.get("v") for tag in node.findall("tag")}
            self.nodes[node.get("id")] = np.array([float(tags[k]) for k in ("local_x", "local_y", "ele")])
        self.ways = {way.get("id"): [ref.get("ref") for ref in way.findall("nd")] for way in root.findall("way")}
        self.lanes = {}
        for relation in root.findall("relation"):
            tags = {tag.get("k"): tag.get("v") for tag in relation.findall("tag")}
            if tags.get("type") != "lanelet":
                continue
            members = {member.get("role"): member.get("ref") for member in relation.findall("member")}
            left = self.line(members["left"])
            right = self.line(members["right"])
            if np.linalg.norm(left[0] - right[0]) > np.linalg.norm(left[0] - right[-1]):
                right = right[::-1]
            direction = left[-1, :2] - left[0, :2]
            across = np.mean(left[:, :2], axis=0) - np.mean(right[:, :2], axis=0)
            if direction[0] * across[1] - direction[1] * across[0] < 0:
                left, right = left[::-1], right[::-1]
            count = max(len(resample(left)), len(resample(right)))
            def equal_samples(line):
                line = resample(line)
                return np.column_stack([np.interp(np.linspace(0, 1, count), np.linspace(0, 1, len(line)), line[:, i]) for i in range(3)])
            center = (equal_samples(left) + equal_samples(right)) / 2
            if "centerline" in members:
                center = self.line(members["centerline"])
                if np.linalg.norm(center[0] - left[0]) > np.linalg.norm(center[-1] - left[0]):
                    center = center[::-1]
            self.lanes[int(relation.get("id"))] = {
                "left": left, "right": right, "center": resample(center),
                "polygon": np.vstack([left, right[::-1]]),
                "speed": min(2.0, max(0.1, float(tags.get("speed_limit", "10")) / 3.6)),
            }

    def line(self, identifier):
        return np.array([self.nodes[node] for node in self.ways[identifier]])

    def nearest_pose(self, pose):
        xy = np.array([pose.position.x, pose.position.y])
        lane = min(self.lanes.values(), key=lambda item: np.min(np.linalg.norm(item["center"][:, :2] - xy, axis=1)))
        index = np.argmin(np.linalg.norm(lane["center"][:, :2] - xy, axis=1))
        if not inside(xy, lane["polygon"]):
            raise ValueError("请将初始位置设置在车道内")
        pose.position.z = float(lane["center"][index, 2])
        return pose

    def route(self, identifiers, start, goal, max_curvature=0.28):
        lanes = [self.lanes[identifier] for identifier in identifiers]
        pieces = []
        for lane in lanes:
            line = lane["center"]
            if pieces:
                gap = np.linalg.norm(pieces[-1][-1, :2] - line[0, :2])
                if gap > 1.5:
                    raise ValueError(f"车道接头间隙 {gap:.2f} m，超过 1.5 m")
                u = pieces[-1][-1, :2] - pieces[-1][-2, :2]
                v = line[1, :2] - line[0, :2]
                angle = math.acos(np.clip(np.dot(u, v) / np.linalg.norm(u) / np.linalg.norm(v), -1, 1))
                if angle > math.radians(45):
                    raise ValueError("车道接头方向突变超过 45°")
            pieces.append(line)
        points = resample(np.vstack(pieces))
        start_xy = [start.position.x, start.position.y]
        goal_xy = [goal.position.x, goal.position.y]
        begin = int(np.argmin(np.linalg.norm(points[:, :2] - start_xy, axis=1)))
        end = int(np.argmin(np.linalg.norm(points[:, :2] - goal_xy, axis=1)))
        if end <= begin + 4:
            raise ValueError("终点必须位于前方，且距起点至少 3 m")
        points = points[max(0, begin - 6):end + 1].copy()
        for _ in range(15):
            candidate = points.copy()
            candidate[1:-1, :2] = (points[:-2, :2] + 2 * points[1:-1, :2] + points[2:, :2]) / 4
            points = candidate
        # Sample every segment, including joins, before accepting a path.
        checked = resample(points, 0.2)
        if any(not any(inside(point, lane["polygon"]) for lane in lanes) for point in checked[1:-1]):
            raise ValueError("轨迹超出车道边界，请修复地图接头")
        delta = np.diff(points[:, :2], axis=0)
        headings = np.unwrap(np.arctan2(delta[:, 1], delta[:, 0]))
        lengths = np.linalg.norm(delta, axis=1)
        if np.any(np.abs(np.diff(headings)) / np.maximum(lengths[1:], 0.01) > max_curvature):
            raise ValueError("轨迹曲率过大，车辆无法跟踪")
        return points, min(lane["speed"] for lane in lanes)
