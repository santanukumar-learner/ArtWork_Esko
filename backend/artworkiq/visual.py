"""Registered page comparison and narrowly scoped, evidence-backed spatial checks."""

import cv2
import numpy as np
import pymupdf as pdf


def _page_image(page, scale):
    pixmap = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB, alpha=False, annots=False)
    return np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, 3)


def _anchors(original, proof):
    detector = cv2.ORB_create(nfeatures=1500)
    first, descriptors_a = detector.detectAndCompute(cv2.cvtColor(original, cv2.COLOR_RGB2GRAY), None)
    second, descriptors_b = detector.detectAndCompute(cv2.cvtColor(proof, cv2.COLOR_RGB2GRAY), None)
    if descriptors_a is None or descriptors_b is None:
        return None
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(descriptors_a, descriptors_b, k=2)
    good = [pair[0] for pair in matches if len(pair) == 2 and pair[0].distance < .75 * pair[1].distance]
    if len(good) < 12:
        return None
    a = np.float32([first[m.queryIdx].pt for m in good])
    b = np.float32([second[m.trainIdx].pt for m in good])
    matrix, inliers = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2.5)
    if matrix is None or inliers is None:
        return None
    inlier_a = a[inliers.ravel() == 1]
    height, width = original.shape[:2]
    if len(inlier_a) < 10 or inliers.mean() < .50 or np.any(np.ptp(inlier_a, axis=0) < [width * .16, height * .16]):
        return None
    return matrix


class PageComparison:
    def __init__(self, original, proof, scale, matrix):
        self.original = original
        self.proof = proof
        self.scale = scale
        self.matrix = matrix
        self.limit = original.shape[1], original.shape[0]
        self.aligned = cv2.warpAffine(proof, matrix, self.limit, flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        smooth_original = cv2.GaussianBlur(original, (3, 3), .65)
        smooth_proof = cv2.GaussianBlur(self.aligned, (3, 3), .65)
        delta = cv2.absdiff(smooth_original, smooth_proof).max(axis=2)
        self.difference = np.uint8(delta > 27)

    def bounds(self, bbox, margin=0):
        x0, y0, x1, y1 = (round(v * self.scale) for v in bbox)
        w, h = self.limit
        return max(x0-margin, 0), max(y0-margin, 0), min(x1+margin, w), min(y1+margin, h)

    def proof_bbox(self, bbox):
        height, width = self.proof.shape[:2]
        return self._transform_bbox(bbox, self.matrix, width, height)

    def original_bbox(self, bbox):
        """Project a verified proof crop back into the source comparison pixels."""
        width, height = self.limit
        return self._transform_bbox(bbox, cv2.invertAffineTransform(self.matrix), width, height)

    def _transform_bbox(self, bbox, matrix, width, height):
        x0, y0, x1, y1 = (v * self.scale for v in bbox)
        corners = cv2.transform(np.float32([[[x0, y0], [x1, y0], [x0, y1], [x1, y1]]]), matrix)[0] / self.scale
        left, top = corners.min(axis=0)
        right, bottom = corners.max(axis=0)
        if left < -.3 or top < -.3 or right > (width / self.scale + .3) or bottom > (height / self.scale + .3):
            return None
        return [round(float(value), 2) for value in (left, top, right, bottom)]

    def protected_delta(self, bbox):
        if self.proof_bbox(bbox) is None:
            return None
        x0, y0, x1, y1 = self.bounds(bbox)
        data = self.difference[y0:y1, x0:x1]
        if not data.size:
            return None
        _, _, areas, _ = cv2.connectedComponentsWithStats(data)
        marks = areas[1:, cv2.CC_STAT_AREA]
        return float(np.mean(data)), int(marks.max()) if marks.size else 0

    def blank(self, bbox):
        target = self.proof_bbox(bbox)
        if target is None:
            return None
        x0, y0, x1, y1 = self.bounds(bbox)
        crop = self.aligned[y0:y1, x0:x1]
        if crop.size < 300:
            return None
        middle = np.median(crop.reshape(-1, 3), axis=0)
        contrast = np.max(np.abs(crop.astype(np.float32) - middle), axis=2)
        foreground = np.uint8(contrast > 35)
        _, _, areas, _ = cv2.connectedComponentsWithStats(foreground)
        marks = areas[1:, cv2.CC_STAT_AREA]
        ratio = float(np.mean(foreground))
        return ratio, int(marks.max()) if marks.size else 0

    def unexpected(self, authorized, *, margin=10):
        mask = self.difference.copy()
        for bbox in authorized:
            x0, y0, x1, y1 = self.bounds(bbox, margin=margin)
            mask[y0:y1, x0:x1] = 0
        # Dilate to group strokes belonging to the same graphic or line.
        grouped = cv2.dilate(mask, np.ones((7, 7), dtype=np.uint8))
        _, labels, regions, _ = cv2.connectedComponentsWithStats(grouped)
        candidates = []
        for index, (x, y, w, h, _area) in enumerate(regions[1:], start=1):
            original_pixels = mask[y:y+h, x:x+w]
            changed = np.count_nonzero(original_pixels & (labels[y:y+h, x:x+w] == index))
            if changed < 90 or min(w, h) < 8:
                continue
            bbox = [round(v/self.scale, 2) for v in (x, y, x+w, y+h)]
            candidates.append((int(changed), bbox))
        return sorted(candidates, reverse=True)[:8]


def compare_pages(original_data: bytes, proof_data: bytes) -> dict[int, PageComparison]:
    results = {}
    with pdf.open(stream=original_data, filetype="pdf") as original, pdf.open(stream=proof_data, filetype="pdf") as proof:
        for index, (before, after) in enumerate(zip(original, proof), start=1):
            scale = min(1.25, 1650 / max(before.rect.width, before.rect.height, after.rect.width, after.rect.height))
            a, b = _page_image(before, scale), _page_image(after, scale)
            if before.rotation or after.rotation:
                continue
            if a.shape == b.shape and np.mean(cv2.absdiff(a, b).max(axis=2) > 24) < .06:
                matrix = np.eye(2, 3, dtype=np.float64)
            else:
                matrix = _anchors(a, b)
            if matrix is not None:
                results[index] = PageComparison(a, b, scale, matrix)
    return results
