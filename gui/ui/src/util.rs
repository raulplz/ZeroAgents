//! Utilidades del navegador: hora local, tema y avisos breves.

use std::time::Duration;

use leptos::prelude::*;
use wasm_bindgen::{JsCast, JsValue};
use zeroagents_core::theme::Theme;

/// Hora local de un epoch en segundos: «14:05», o «jue 14:05» si falta más de un día.
pub fn clock(epoch: Option<f64>, now: f64) -> String {
    let Some(epoch) = epoch.filter(|e| *e > 0.0) else {
        return "—".into();
    };
    let d = js_sys::Date::new(&JsValue::from_f64(epoch * 1000.0));
    let hm = format!("{:02}:{:02}", d.get_hours(), d.get_minutes());
    if epoch - now > 86_400.0 {
        let day = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"][d.get_day() as usize % 7];
        format!("{day} {hm}")
    } else {
        hm
    }
}

/// Hora actual del navegador en epoch (segundos).
pub fn now() -> f64 {
    js_sys::Date::now() / 1000.0
}

/// Vuelca el tema en variables CSS de `:root`: la página cambia sola.
pub fn apply_theme(theme: &Theme) {
    let Some(root) = document().document_element() else { return };
    let style = root.unchecked_ref::<web_sys::HtmlElement>().style();
    for (name, value) in theme.css_variables(&zeroagents_core::theme::css_map()) {
        let _ = style.set_property(name, &value);
    }
    let _ = root.set_attribute("data-modo", if theme.is_light() { "claro" } else { "oscuro" });
    let _ = root.set_attribute("data-estilo", if zeroagents_core::theme::is_dot(theme) { "dot" } else { "frost" });
    pixel_sizes(&style);
    watch_pixel_ratio();
}

/// Tamaños nítidos para Departure Mono (rejilla de 11 px): múltiplos de 11 píxeles físicos pasados a px CSS
/// con la densidad de la pantalla. `--px-t` texto (~15 px CSS), `--px-g` doble y `--px-e` cuádruple.
fn pixel_sizes(style: &web_sys::CssStyleDeclaration) {
    let dpr = web_sys::window().map(|w| w.device_pixel_ratio()).filter(|d| *d > 0.0).unwrap_or(1.0);
    let t = crisp_size(dpr, 15.0);
    for (name, n) in [("--px-t", 1.0), ("--px-g", 2.0), ("--px-e", 4.0)] {
        let _ = style.set_property(name, &format!("{:.3}px", t * n));
    }
}

/// Múltiplo de 11 px físicos más cercano por arriba a `target` px CSS.
fn crisp_size(dpr: f64, target: f64) -> f64 {
    11.0 * (target * dpr / 11.0 - 0.2).ceil().max(1.0) / dpr
}

/// Recalcula los tamaños al cambiar de monitor o de zoom (una sola vez por página).
fn watch_pixel_ratio() {
    thread_local!(static ON: std::cell::Cell<bool> = const { std::cell::Cell::new(false) });
    if ON.with(|on| on.replace(true)) {
        return;
    }
    let _ = window_event_listener(leptos::ev::resize, |_| {
        if let Some(root) = document().document_element() {
            pixel_sizes(&root.unchecked_ref::<web_sys::HtmlElement>().style());
        }
    });
}

/// Aviso breve abajo a la derecha.
#[derive(Clone, Copy)]
pub struct Toast(pub RwSignal<Option<(String, bool)>>);

impl Toast {
    pub fn show(self, text: impl Into<String>, error: bool) {
        let text = text.into();
        self.0.set(Some((text.clone(), error)));
        let signal = self.0;
        set_timeout(
            move || {
                if signal.with_untracked(|t| t.as_ref().is_some_and(|(x, _)| *x == text)) {
                    signal.set(None);
                }
            },
            Duration::from_millis(4200),
        );
    }
}
