"""Simple photo checks: focus, light, whether it looks like a plant, and whether a face is visible.

These are rough measurements, not a diagnosis. The cut-offs were chosen by hand and need checking
against real photos from the field.
"""
import cv2
import numpy as np

VERSION = "photo-check-0.1"
SIDE = 800
_faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def check(data: bytes) -> dict:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("photo could not be opened")
    scale = SIDE / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hue, sat, val = cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV))
    sharp = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    light = float(grey.mean())
    # Green to yellow-brown, so that a sick or dry leaf still counts as a plant.
    leafy = float(((hue >= 12) & (hue <= 90) & (sat > 45) & (val > 35)).mean())
    faces = _faces.detectMultiScale(grey, 1.1, 8, minSize=(60, 60))

    problems = []
    if light < 45:
        problems.append("too_dark")
    elif light > 225:
        problems.append("too_bright")
    if sharp < 40:
        problems.append("blurry")
    concerns = []
    if leafy < 0.08:
        concerns.append("may_not_be_a_plant")
    if len(faces):
        concerns.append("may_show_a_person")
    return {"version": VERSION, "sharpness": round(sharp, 1), "brightness": round(light, 1),
            "plant_share": round(leafy, 3), "problems": problems, "concerns": concerns}
