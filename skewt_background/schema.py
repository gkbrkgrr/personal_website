import json
import numpy as np


def serialize_background(data, fp):
    json.dump(data, fp, indent=2, ensure_ascii=False)


def deserialize_background(fp):
    return json.load(fp)


class NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        return super().default(obj)
