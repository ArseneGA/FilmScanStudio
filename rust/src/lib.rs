//! Accélérations optionnelles du moteur FilmScan Studio.
//!
//! Seules les fonctions où la mesure (bench/bench_core.py) montre un gain sont portées :
//!   - `apply_lut`      : application d'une courbe (réplique `np.interp` sur une table) ;
//!   - `develop_tone`   : étapes 1 à 4 de `develop()` (exposition / balance, noirs / blancs,
//!                        ombres / hautes lumières, luminosité, contraste, gamma), en une passe ;
//!   - `develop_color`  : écrêtage, courbes L/R/V/B, saturation / vibrance, en une passe ;
//!   - `invert_power`   : cœur des conversions « densité » et « rapport ».
//! Chaque fonction réplique l'ordre des opérations float32 de la version Python ; la
//! tolérance est vérifiée par tests/test_accel.py. Sans ce module, Python est utilisé.
use numpy::{IntoPyArray, PyArrayDyn, PyArrayMethods, PyReadonlyArray1, PyReadonlyArrayDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rayon::prelude::*;

const LUMA: [f32; 3] = [0.2126, 0.7152, 0.0722];
const PIX_PER_TASK: usize = 4096;

/// `np.maximum` : propage NaN (contrairement à f32::max).
#[inline(always)]
fn npmax(a: f32, b: f32) -> f32 {
    if a.is_nan() || a > b { a } else { b }
}

/// `np.clip(a, lo, hi)`
#[inline(always)]
fn npclip(a: f32, lo: f32, hi: f32) -> f32 {
    if a.is_nan() { a } else if a < lo { lo } else if a > hi { hi } else { a }
}

/// `np.interp(v, arange(n+1), lut)` calculé en f64 comme NumPy.
#[inline(always)]
fn interp(v: f32, lut: &[f32]) -> f32 {
    let n = lut.len() - 1;
    let x = v as f64;
    if x.is_nan() {
        return f32::NAN;
    }
    if x <= 0.0 {
        return lut[0];
    }
    if x >= n as f64 {
        return lut[n];
    }
    let j = x.floor() as usize;
    let slope = lut[j + 1] as f64 - lut[j] as f64;
    (slope * (x - j as f64) + lut[j] as f64) as f32
}

#[inline(always)]
fn apply_curve(p: f32, lut: &[f32]) -> f32 {
    interp(npclip(p, 0.0, 1.0) * (lut.len() - 1) as f32, lut)
}

#[inline(always)]
fn smooth(e0: f32, e1_minus_e0: f32, x: f32) -> f32 {
    let t = npclip((x - e0) / e1_minus_e0, 0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn shape3(shape: &[usize]) -> PyResult<usize> {
    if shape.len() != 3 || !(shape[2] == 1 || shape[2] == 3) {
        return Err(PyValueError::new_err("tableau HxWxC attendu (C = 1 ou 3)"));
    }
    Ok(shape[2])
}

fn to_py<'py>(py: Python<'py>, out: Vec<f32>, shape: &[usize]) -> PyResult<Bound<'py, PyArrayDyn<f32>>> {
    out.into_pyarray_bound(py).reshape(shape.to_vec())
}

/// Courbe : `apply_lut(x, lut)` (toute forme, contigu).
#[pyfunction]
fn apply_lut<'py>(py: Python<'py>, x: PyReadonlyArrayDyn<'py, f32>, lut: PyReadonlyArray1<'py, f32>)
    -> PyResult<Bound<'py, PyArrayDyn<f32>>> {
    let shape = x.shape().to_vec();
    let xs = x.as_slice().map_err(|_| PyValueError::new_err("x doit être contigu"))?;
    let l = lut.as_slice().map_err(|_| PyValueError::new_err("lut doit être contiguë"))?;
    if l.len() < 2 {
        return Err(PyValueError::new_err("lut trop courte"));
    }
    let mut out = vec![0f32; xs.len()];
    py.allow_threads(|| {
        out.par_chunks_mut(PIX_PER_TASK * 3).zip(xs.par_chunks(PIX_PER_TASK * 3)).for_each(|(o, i)| {
            for (a, b) in o.iter_mut().zip(i) {
                *a = apply_curve(*b, l);
            }
        })
    });
    to_py(py, out, &shape)
}

/// Étapes 1 à 4 de develop(). Les paramètres absents (None) sont des étapes sautées, comme en Python.
#[pyfunction]
#[pyo3(signature = (x, gain=None, blacks_whites=None, shadows_highlights=None, brightness=None,
                    contrast=None, gamma_inv=None))]
#[allow(clippy::too_many_arguments)]
fn develop_tone<'py>(py: Python<'py>, x: PyReadonlyArrayDyn<'py, f32>, gain: Option<Vec<f32>>,
                     blacks_whites: Option<(f32, f32)>, shadows_highlights: Option<(f32, f32)>,
                     brightness: Option<f32>, contrast: Option<f32>, gamma_inv: Option<f32>)
    -> PyResult<Bound<'py, PyArrayDyn<f32>>> {
    let shape = x.shape().to_vec();
    let nc = shape3(&shape)?;
    if let Some(g) = &gain {
        if g.len() != nc {
            return Err(PyValueError::new_err("gain : une valeur par canal"));
        }
    }
    let xs = x.as_slice().map_err(|_| PyValueError::new_err("x doit être contigu"))?;
    let mut out = vec![0f32; xs.len()];
    let gamma = 2.2f32;
    let inv_gamma = (1.0f64 / 2.2f64) as f32;
    let span = 0.6f32; // (0.6 - 0.0) et (1.0 - 0.4) en double -> même float32
    py.allow_threads(|| {
        out.par_chunks_mut(PIX_PER_TASK * nc).zip(xs.par_chunks(PIX_PER_TASK * nc)).for_each(|(o, i)| {
            for (po, pi) in o.chunks_exact_mut(nc).zip(i.chunks_exact(nc)) {
                let mut p = [0f32; 3];
                p[..nc].copy_from_slice(pi);
                if let Some(g) = &gain {
                    for c in 0..nc {
                        let lin = npmax(p[c], 0.0).powf(gamma) * g[c];
                        p[c] = npmax(lin, 0.0).powf(inv_gamma);
                    }
                }
                if let Some((b, den)) = blacks_whites {
                    for v in p.iter_mut().take(nc) {
                        *v = (*v - b) / den;
                    }
                }
                if let Some((c1, c2)) = shadows_highlights {
                    let l = if nc == 3 { p[0] * LUMA[0] + p[1] * LUMA[1] + p[2] * LUMA[2] } else { p[0] };
                    let l = npclip(l, 0.0, 1.0);
                    let a = c1 * (1.0 - smooth(0.0, span, l));
                    let bb = c2 * smooth(0.4, span, l);
                    for v in p.iter_mut().take(nc) {
                        *v = (*v + a) + bb;
                    }
                }
                if let Some(br) = brightness {
                    for v in p.iter_mut().take(nc) {
                        *v += br;
                    }
                }
                if let Some(k) = contrast {
                    for v in p.iter_mut().take(nc) {
                        *v = 0.5 + (*v - 0.5) * k;
                    }
                }
                if let Some(gi) = gamma_inv {
                    for v in p.iter_mut().take(nc) {
                        *v = npmax(*v, 0.0).powf(gi);
                    }
                }
                po.copy_from_slice(&p[..nc]);
            }
        })
    });
    to_py(py, out, &shape)
}

/// Écrêtage [0,1], courbe L (tous canaux), courbes R/V/B, saturation / vibrance (a, v).
#[pyfunction]
#[pyo3(signature = (x, lut_l=None, lut_r=None, lut_g=None, lut_b=None, sat_vib=None))]
fn develop_color<'py>(py: Python<'py>, x: PyReadonlyArrayDyn<'py, f32>, lut_l: Option<PyReadonlyArray1<'py, f32>>,
                      lut_r: Option<PyReadonlyArray1<'py, f32>>, lut_g: Option<PyReadonlyArray1<'py, f32>>,
                      lut_b: Option<PyReadonlyArray1<'py, f32>>, sat_vib: Option<(f32, f32)>)
    -> PyResult<Bound<'py, PyArrayDyn<f32>>> {
    let shape = x.shape().to_vec();
    let nc = shape3(&shape)?;
    let xs = x.as_slice().map_err(|_| PyValueError::new_err("x doit être contigu"))?;
    let sl = |a: &Option<PyReadonlyArray1<'py, f32>>| -> PyResult<Option<Vec<f32>>> {
        match a {
            None => Ok(None),
            Some(v) => {
                let s = v.as_slice().map_err(|_| PyValueError::new_err("table non contiguë"))?;
                if s.len() < 2 { return Err(PyValueError::new_err("table trop courte")); }
                Ok(Some(s.to_vec()))
            }
        }
    };
    let ll = sl(&lut_l)?;
    let lc = [sl(&lut_r)?, sl(&lut_g)?, sl(&lut_b)?];
    if nc == 1 && (lc.iter().any(|l| l.is_some()) || sat_vib.is_some()) {
        return Err(PyValueError::new_err("courbes R/V/B et saturation : image couleur requise"));
    }
    let mut out = vec![0f32; xs.len()];
    py.allow_threads(|| {
        out.par_chunks_mut(PIX_PER_TASK * nc).zip(xs.par_chunks(PIX_PER_TASK * nc)).for_each(|(o, i)| {
            for (po, pi) in o.chunks_exact_mut(nc).zip(i.chunks_exact(nc)) {
                let mut p = [0f32; 3];
                for c in 0..nc {
                    p[c] = npclip(pi[c], 0.0, 1.0);
                }
                if let Some(l) = &ll {
                    for v in p.iter_mut().take(nc) {
                        *v = apply_curve(*v, l);
                    }
                }
                for (c, l) in lc.iter().enumerate() {
                    if let Some(l) = l {
                        p[c] = apply_curve(p[c], l);
                    }
                }
                if let Some((a, vb)) = sat_vib {
                    let y = p[0] * LUMA[0] + p[1] * LUMA[1] + p[2] * LUMA[2];
                    let ch = [p[0] - y, p[1] - y, p[2] - y];
                    let m = ch[0].abs().max(ch[1].abs()).max(ch[2].abs());
                    let mag = npclip(m * 2.0, 0.0, 1.0);
                    let f = npmax(a * (1.0 + vb * (1.0 - mag)), 0.0);
                    for c in 0..3 {
                        p[c] = npclip(y + ch[c] * f, 0.0, 1.0);
                    }
                }
                po.copy_from_slice(&p[..nc]);
            }
        })
    });
    to_py(py, out, &shape)
}

/// Conversion densité / rapport : e = (b / max(x, eps))^g ; o = (e - lo) / den ; densité : o = max(o, 0)^(1/2.2).
#[pyfunction]
#[pyo3(signature = (x, base, g, lo, den, eps, post_gamma))]
#[allow(clippy::too_many_arguments)]
fn invert_power<'py>(py: Python<'py>, x: PyReadonlyArrayDyn<'py, f32>, base: Vec<f32>, g: f32, lo: Vec<f32>,
                     den: Vec<f32>, eps: f32, post_gamma: bool) -> PyResult<Bound<'py, PyArrayDyn<f32>>> {
    let shape = x.shape().to_vec();
    let nc = shape3(&shape)?;
    if base.len() != nc || lo.len() != nc || den.len() != nc {
        return Err(PyValueError::new_err("base, lo, den : une valeur par canal"));
    }
    let xs = x.as_slice().map_err(|_| PyValueError::new_err("x doit être contigu"))?;
    let mut out = vec![0f32; xs.len()];
    let inv_gamma = (1.0f64 / 2.2f64) as f32;
    py.allow_threads(|| {
        out.par_chunks_mut(PIX_PER_TASK * nc).zip(xs.par_chunks(PIX_PER_TASK * nc)).for_each(|(o, i)| {
            for (po, pi) in o.chunks_exact_mut(nc).zip(i.chunks_exact(nc)) {
                for c in 0..nc {
                    let e = (base[c] / npmax(pi[c], eps)).powf(g);
                    let mut v = (e - lo[c]) / den[c];
                    if post_gamma {
                        v = npmax(v, 0.0).powf(inv_gamma);
                    }
                    po[c] = v;
                }
            }
        })
    });
    to_py(py, out, &shape)
}

#[pymodule]
fn filmscan_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(apply_lut, m)?)?;
    m.add_function(wrap_pyfunction!(develop_tone, m)?)?;
    m.add_function(wrap_pyfunction!(develop_color, m)?)?;
    m.add_function(wrap_pyfunction!(invert_power, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
