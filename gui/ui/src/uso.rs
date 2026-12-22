//! Historial de uso: tokens por día, modelo y carpeta (`zeroagents uso`).

use leptos::prelude::*;
use leptos::task::spawn_local;
use serde::Serialize;
use zeroagents_core::fmt;
use zeroagents_core::model::{Cifras, Uso as Datos, UsoDia};

use crate::app::Ctx;
use crate::tauri;

#[derive(Serialize)]
struct Args {
    dias: u32,
}

const RANGOS: [u32; 3] = [7, 14, 30];

#[component]
pub fn Uso() -> impl IntoView {
    let ctx = Ctx::get();
    let dias = RwSignal::new(14u32);
    let datos = RwSignal::new(None::<Result<Datos, String>>);
    Effect::new(move |_| {
        let n = dias.get();
        spawn_local(async move {
            let r = tauri::invoke::<_, Datos>("uso", &Args { dias: n }).await;
            // Si mientras tanto se ha elegido otro rango (o se ha salido), esta respuesta ya no vale.
            if dias.try_get_untracked() == Some(n) {
                datos.set(Some(r));
            }
        });
    });
    let home = Memo::new(move |_| ctx.board.with(|b| b.as_ref().map(|b| b.home.clone()).unwrap_or_default()));

    let cuerpo = move || {
        datos.with(|d| match d {
            None => view! { <div class="vacio"><b>"SUMANDO"</b>"La primera vez se leen todos los registros."</div> }.into_any(),
            Some(Err(e)) => view! { <div class="panel vacio"><b>"SIN DATOS"</b>{e.clone()}</div> }.into_any(),
            Some(Ok(d)) if d.total.peticiones == 0 => {
                view! { <div class="panel vacio"><b>"SIN USO"</b>"No hay uso registrado en esos días."</div> }.into_any()
            }
            Some(Ok(d)) => home.with(|h| contenido(d, h)).into_any(),
        })
    };

    view! {
        <header class="cabecera">
            <div>
                <div class="pre">"SYS://USO · CLAUDE Y CODEX"</div>
                <h1>"Uso"</h1>
            </div>
            <div class="chips">
                {RANGOS
                    .map(|n| view! {
                        <button class=move || if dias.get() == n { "chip on" } else { "chip" } on:click=move |_| dias.set(n)>
                            <i></i>{format!("{n} días")}
                        </button>
                    })
                    .collect_view()}
            </div>
        </header>
        {cuerpo}
    }
}

fn contenido(d: &Datos, home: &str) -> impl IntoView + use<> {
    let t = d.total;
    let dato = |k: &'static str, v: String, s: &'static str, clase: &'static str| {
        view! { <div class=clase><div class="k">{k}</div><div class="v">{v}</div><div class="s">{s}</div></div> }
    };
    let modelos = d
        .modelos
        .iter()
        .map(|m| (format!("{} · {}", fmt::platform(&m.plataforma), fmt::model(Some(&m.modelo))), m.cifras))
        .collect();
    let carpetas = d.proyectos.iter().take(10).map(|p| (fmt::place(&p.carpeta, home), p.cifras)).collect();
    view! {
        <section class="resumen uso-resumen">
            {dato("Nuevos", fmt::tokens(t.nuevos()), "tokens de entrada, escritura en caché y salida", "panel dato principal")}
            {dato("Salida", fmt::tokens(t.salida), "lo que han escrito", "panel dato")}
            {dato("Caché", fmt::tokens(t.cache), "releída; va aparte", "panel dato")}
            {dato("Peticiones", t.peticiones.to_string(), "respuestas de los modelos", "panel dato")}
        </section>
        <h2 class="seccion">"Tokens nuevos por día"</h2>
        {barras(&d.dias)}
        <h2 class="seccion">"Por modelo"</h2>
        {tabla("Modelo", modelos)}
        <h2 class="seccion">"Por carpeta"</h2>
        {tabla("Carpeta", carpetas)}
    }
}

/// «2026-12-22» → «22/12».
fn corta(dia: &str) -> String {
    let mut p = dia.split('-').skip(1);
    let (mes, d) = (p.next().unwrap_or("?"), p.next().unwrap_or("?"));
    format!("{d}/{mes}")
}

fn barras(dias: &[UsoDia]) -> impl IntoView + use<> {
    let tope = dias.iter().map(|d| d.cifras.nuevos()).max().unwrap_or(0).max(1) as f64;
    // Con muchos días no caben todas las etiquetas: una de cada tres, contando desde hoy.
    let paso = if dias.len() > 14 { 3 } else { 1 };
    let n = dias.len();
    let columnas = dias
        .iter()
        .enumerate()
        .map(|(i, d)| {
            let v = d.cifras.nuevos();
            let titulo = format!("{}: {} nuevos, {} de salida", corta(&d.dia), fmt::tokens(v), fmt::tokens(d.cifras.salida));
            let etiqueta = (n - 1 - i).is_multiple_of(paso);
            view! {
                <div class="col" title=titulo>
                    <span class="n">{etiqueta.then(|| if v > 0 { fmt::tokens(v) } else { String::new() })}</span>
                    <div class="hueco"><i style:height=format!("{:.1}%", 100.0 * v as f64 / tope)></i></div>
                    <span class="d">{etiqueta.then(|| corta(&d.dia))}</span>
                </div>
            }
        })
        .collect_view();
    view! { <div class="panel uso-dias">{columnas}</div> }
}

fn tabla(titulo: &'static str, filas: Vec<(String, Cifras)>) -> impl IntoView {
    let tope = filas.iter().map(|(_, c)| c.nuevos()).max().unwrap_or(0).max(1) as f64;
    let filas = filas
        .into_iter()
        .map(|(nombre, c)| {
            view! {
                <div class="fila-u">
                    <div class="nombre" title=nombre.clone()>{nombre.clone()}</div>
                    <div class="pista fina"><i style:width=format!("{:.1}%", 100.0 * c.nuevos() as f64 / tope)></i></div>
                    <div class="num">{fmt::tokens(c.nuevos())}</div>
                    <div class="num medio">{fmt::tokens(c.salida)}</div>
                    <div class="num medio">{fmt::tokens(c.cache)}</div>
                    <div class="num medio">{c.peticiones}</div>
                </div>
            }
        })
        .collect_view();
    view! {
        <div class="panel uso-tabla">
            <div class="fila-u cab">
                <div>{titulo}</div><div></div><div class="num">"Nuevos"</div><div class="num medio">"Salida"</div>
                <div class="num medio">"Caché"</div><div class="num medio">"Peticiones"</div>
            </div>
            {filas}
        </div>
    }
}
