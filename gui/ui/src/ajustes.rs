//! Ajustes: qué agentes salen y de cuáles se ven los límites de 5 h y semanales.
//! Los guarda el CLI de Python (`zeroagents ajustes`), igual que la tecla `s` del panel
//! de terminal; el panel los aplica en el siguiente segundo.

use leptos::prelude::*;
use leptos::task::spawn_local;
use serde::Serialize;
use zeroagents_core::model::{AjustePlataforma, Ajustes as Datos};

use crate::app::Ctx;
use crate::tauri::{self, NoArgs};

#[derive(Serialize)]
struct Args {
    seccion: &'static str,
    agente: String,
    valor: bool,
}

#[component]
pub fn Ajustes() -> impl IntoView {
    let ctx = Ctx::get();
    let datos = RwSignal::new(None::<Result<Datos, String>>);
    spawn_local(async move { datos.set(Some(tauri::invoke::<_, Datos>("ajustes", &NoArgs {}).await)) });

    let cambiar = move |seccion: &'static str, agente: String, valor: bool| {
        spawn_local(async move {
            match tauri::invoke::<_, Datos>("set_ajuste", &Args { seccion, agente, valor }).await {
                Ok(d) => {
                    datos.set(Some(Ok(d)));
                    ctx.toast.show("AJUSTE GUARDADO", false);
                }
                Err(e) => ctx.toast.show(e, true),
            }
        });
    };

    let interruptor = move |p: &AjustePlataforma, seccion: &'static str, on: bool| {
        let id = p.id.clone();
        view! {
            <span
                class=if on { "chip on" } else { "chip" }
                role="switch"
                aria-checked=on.to_string()
                tabindex="0"
                on:click=move |_| cambiar(seccion, id.clone(), !on)
            >
                <i></i>
                {p.nombre.clone()}
            </span>
        }
    };

    let cuerpo = move || {
        datos.with(|d| match d {
            None => view! { <div class="vacio"><b>"CARGANDO"</b></div> }.into_any(),
            Some(Err(e)) => view! { <div class="panel vacio"><b>"SIN AJUSTES"</b>{e.clone()}</div> }.into_any(),
            Some(Ok(d)) => {
                let agentes = d.plataformas.iter().map(|p| interruptor(p, "agentes", p.agentes)).collect_view();
                let limites = d
                    .plataformas
                    .iter()
                    .filter_map(|p| p.limites.map(|on| interruptor(p, "limites", on)))
                    .collect_view();
                let avisos = d
                    .plataformas
                    .iter()
                    .filter_map(|p| p.avisos.map(|on| interruptor(p, "avisos", on)))
                    .collect_view();
                let sin_limites: Vec<String> =
                    d.plataformas.iter().filter(|p| p.limites.is_none()).map(|p| p.nombre.clone()).collect();
                view! {
                    <h2 class="seccion">"Agentes que salen"</h2>
                    <div class="panel ajustes">
                        <p>"Las sesiones de las plataformas apagadas no salen en ninguna vista."</p>
                        <div class="chips">{agentes}</div>
                    </div>
                    <h2 class="seccion">"Límites de 5 h y semanales"</h2>
                    <div class="panel ajustes">
                        <p>"Los que se ven en la cabecera de Sesiones."</p>
                        <div class="chips">{limites}</div>
                        {(!sin_limites.is_empty()).then(|| view! {
                            <p class="nota">{format!("{} no da límites de cuenta.", sin_limites.join(" y "))}</p>
                        })}
                    </div>
                    <h2 class="seccion">"Avisos de límites"</h2>
                    <div class="panel ajustes">
                        <p>"Una notificación al llegar al 80 % y al 95 % de un límite, y otra cuando se renueva."</p>
                        <div class="chips">{avisos}</div>
                    </div>
                    <p class="nota">
                        {format!("Se guardan en {}. ", d.ruta)}
                        "También con " <code>"zeroagents ajustes"</code> " o la tecla s del panel de terminal."
                    </p>
                }
                .into_any()
            }
        })
    };

    view! {
        <header class="cabecera">
            <div>
                <div class="pre">"SYS://AJUSTES"</div>
                <h1>"Ajustes"</h1>
            </div>
            <div class="lado">"SE APLICAN AL MOMENTO"</div>
        </header>
        {cuerpo}
    }
}
