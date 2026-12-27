"""The two baselines compared in the blueprint: a small CNN, and a frozen DINOv2 with a small classifier."""
import timm
import torch
from torch import nn

from data import CLASSES

NAMES = {"cnn": "mobilenetv3_small_100.lamb_in1k", "dinov2": "vit_small_patch14_dinov2.lvd142m"}


class Net(nn.Module):
    def __init__(self, kind: str, pretrained: bool):
        super().__init__()
        extra = {"img_size": 224} if kind == "dinov2" else {}
        self.kind = kind
        self.body = timm.create_model(NAMES[kind], pretrained=pretrained, num_classes=0, **extra)
        with torch.no_grad():
            width = self.body.eval()(torch.zeros(1, 3, 224, 224)).shape[1]
        self.head = nn.Linear(width, len(CLASSES))
        if kind == "dinov2":
            self.body.requires_grad_(False)

    def train(self, mode: bool = True):
        super().train(mode)
        if self.kind == "dinov2":
            self.body.eval()
        return self

    def forward(self, image):
        return self.head(self.body(image))

    def settings(self) -> dict:
        c = self.body.pretrained_cfg
        return {"size": 224, "resize": 256, "mean": list(c["mean"]), "std": list(c["std"])}
