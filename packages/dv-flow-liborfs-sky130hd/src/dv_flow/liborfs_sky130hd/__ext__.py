import os

def dvfm_packages():
    d = os.path.dirname(os.path.abspath(__file__))
    return {
        'orfs.sky130hd': os.path.join(d, "flow.dv"),
    }
