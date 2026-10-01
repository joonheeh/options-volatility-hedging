"""Paired circular moving-block bootstrap of date-level squared errors."""
import numpy as np


def paired_gain_ci(loss_a, loss_b, block_length=20, draws=2000, seed=812):
    a,b = np.asarray(loss_a,float),np.asarray(loss_b,float)
    if a.ndim != 1 or a.shape != b.shape or len(a) < block_length or block_length < 1 or draws < 2:
        raise ValueError("Matched date arrays and valid block length/draw count required")
    if not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)) or np.any(a<0) or np.any(b<0) or a.mean()<=0:
        raise ValueError("Finite nonnegative losses, positive baseline mean required")
    n=len(a); rng=np.random.default_rng(seed)
    starts=rng.integers(0,n,size=(draws,int(np.ceil(n/block_length))))
    index=((starts[:,:,None]+np.arange(block_length))%n).reshape(draws,-1)[:,:n]
    means_a,means_b=a[index].mean(axis=1),b[index].mean(axis=1)
    if np.any(means_a<=0):
        raise ValueError("Zero baseline loss in bootstrap sample")
    gains=1-means_b/means_a
    return {"gain":float(1-b.mean()/a.mean()),"ci95":np.quantile(gains,[.025,.975]).tolist(),
            "loss_difference":float((b-a).mean()),"dates":n,"block_length":block_length,
            "draws":draws,"seed":seed}
