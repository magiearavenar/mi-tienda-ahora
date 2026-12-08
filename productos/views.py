from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth import login, authenticate
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.models import User
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.db import models
import json
import requests
import os
from .models import Producto, Categoria, Tag, Pedido, DetallePedido, ImagenPersonalizacion, FotoTemporal, Pago, Slide, ConfiguracionSitio, SeccionCategoria, BannerFidelizacion, FooterConfig, SobreMi, Contacto, Informacion, Suscripcion, RedSocial, ImagenProducto, ProyectoPortafolio, InstagramConfig, Descuento, Resena, TokenDescarga, AgendaMes, OrdenHome
from .services import MercadoPagoService
from .instagram_service import InstagramService
from .forms import RegistroForm

def home(request):
    productos = Producto.objects.filter(activo=True).order_by('-fecha_creacion')[:8]
    categorias = Categoria.objects.filter(visible_navegacion=True)
    slides = Slide.objects.filter(activo=True)
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    banners = BannerFidelizacion.objects.filter(activo=True)

    # Instagram desactivado temporalmente
    instagram_config = None
    instagram_posts = []

    secciones_categorias = SeccionCategoria.objects.filter(activo=True)
    secciones_con_productos = []
    for seccion in secciones_categorias:
        productos_seccion = Producto.objects.filter(categoria=seccion.categoria, activo=True)[:12]
        secciones_con_productos.append({'seccion': seccion, 'productos': productos_seccion})

    agenda_mes = AgendaMes.objects.filter(activo=True).select_related('producto').first()

    orden_obj = OrdenHome.objects.first()
    SECCIONES_DEFAULT = ['slideshow', 'banners', 'recien_llegados', 'categorias', 'agenda_mes', 'instagram']
    orden_secciones = orden_obj.orden if orden_obj and orden_obj.orden else SECCIONES_DEFAULT

    return render(request, 'home.html', {
        'productos': productos,
        'categorias': categorias,
        'slides': slides,
        'config': config,
        'banners': banners,
        'secciones_categorias': secciones_con_productos,
        'instagram_posts': instagram_posts,
        'instagram_config': instagram_config,
        'agenda_mes': agenda_mes,
        'orden_secciones': orden_secciones,
    })

def productos_por_categoria(request, categoria_id):
    categoria = get_object_or_404(Categoria, id=categoria_id)
    productos = Producto.objects.filter(categoria=categoria, activo=True)
    categorias = Categoria.objects.filter(visible_navegacion=True)
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    banners = BannerFidelizacion.objects.filter(activo=True)
    return render(request, 'productos.html', {
        'productos': productos,
        'categoria': categoria,
        'categorias': categorias,
        'config': config,
        'banners': banners
    })
def redirigir_producto_por_id(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    return redirect('detalle_producto', slug=producto.slug, permanent=True)


def detalle_producto(request, slug):
    producto = get_object_or_404(Producto, slug=slug, activo=True)
    categorias = Categoria.objects.filter(visible_navegacion=True)
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    atributos = producto.atributos.prefetch_related('valores').all()
    resenas = producto.resenas.filter(aprobada=True)
    promedio_resenas = resenas.aggregate(avg=models.Avg('puntuacion'))['avg']

    # Precio minimo para mostrar "Desde $X"
    precio_minimo = float(producto.precio)
    tiene_variantes = False
    for atributo in atributos:
        for v in atributo.valores.filter(activo=True):
            tiene_variantes = True
            precio_variante = float(v.precio) if float(v.precio) > 0 else float(producto.precio)
            if precio_variante < precio_minimo:
                precio_minimo = precio_variante

    # Si hay opciones, el precio minimo es el menor precio de opcion
    opciones = list(producto.opciones.all())
    if opciones:
        precio_minimo_opcion = min(float(o.precio) for o in opciones)
        precio_minimo = precio_minimo_opcion

    # Serializar variantes para JS
    variantes_json = []
    for atributo in atributos:
        valores = []
        for v in atributo.valores.filter(activo=True):
            valores.append({
                'id': v.id,
                'valor': v.valor,
                'precio_extra': 0,
                'stock': v.stock,
                'imagen': v.imagen_producto.imagen.url if v.imagen_producto and v.imagen_producto.imagen else None,
            })
        variantes_json.append({'nombre': atributo.nombre, 'valores': valores})

    # Opciones de precio
    opciones_json = []
    for op in opciones:
        opciones_json.append({
            'id': op.id,
            'nombre': op.nombre,
            'precio': float(op.precio),
        })

    return render(request, 'detalle_producto.html', {
        'producto': producto,
        'categorias': categorias,
        'config': config,
        'atributos': atributos,
        'variantes_json': json.dumps(variantes_json),
        'opciones_json': json.dumps(opciones_json),
        'precio_minimo': precio_minimo,
        'tiene_variantes': tiene_variantes,
        'resenas': resenas,
        'promedio_resenas': promedio_resenas,
        'total_resenas': resenas.count(),
    })

def carrito(request):
    return render(request, 'carrito.html')


@require_POST
def crear_resena(request, slug):
    producto = get_object_or_404(Producto, slug=slug, activo=True)
    nombre = request.POST.get('nombre', '').strip()
    puntuacion = int(request.POST.get('puntuacion', 5))
    comentario = request.POST.get('comentario', '').strip()
    if nombre and comentario and 1 <= puntuacion <= 5:
        Resena.objects.create(
            producto=producto, nombre=nombre,
            puntuacion=puntuacion, comentario=comentario
        )
        messages.success(request, 'Tu reseña fue enviada y será publicada tras revisión.')
    else:
        messages.error(request, 'Por favor completa todos los campos.')
    return redirect('detalle_producto', slug=producto.slug)

def registro(request):
    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            user = form.save()
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email', '')
            # Asociar pedidos de invitado con el mismo email
            if email:
                Pedido.objects.filter(usuario=None, email_cliente=email).update(usuario=user)
                TokenDescarga.objects.filter(pedido__usuario=user, email_destino=email).update(email_destino=email)
            messages.success(request, f'Cuenta creada para {username}')
            login(request, user)
            _enviar_bienvenida(user)
            return redirect('home')
    else:
        form = RegistroForm()
    return render(request, 'registro.html', {'form': form})


def _enviar_bienvenida(user):
    """Genera cupón único de 10% y envía email de bienvenida."""
    try:
        from django.utils import timezone
        from django.template.loader import render_to_string
        from django.core.mail import send_mail
        import random, string

        # Generar código único
        codigo = 'MAGIE-' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

        # Crear descuento
        Descuento.objects.create(
            nombre=f'Bienvenida {user.username}',
            codigo=codigo,
            tipo='porcentaje',
            valor=10,
            aplica_a='todos',
            activo=True,
            fecha_inicio=timezone.now().date(),
            fecha_fin=timezone.now().date() + timezone.timedelta(days=5),
            usos_maximos=1,
        )

        # Enviar email si tiene correo
        if user.email:
            html = render_to_string('emails/bienvenida.html', {
                'nombre_usuario': user.username,
                'codigo_cupon': codigo,
            })
            send_mail(
                subject='✨ ¡Bienvenida(o) a Mundo Magie! Tu regalo te espera',
                message='',
                from_email=None,
                recipient_list=[user.email],
                html_message=html,
                fail_silently=True,
            )
    except Exception as e:
        import logging
        logging.error(f'Error enviando bienvenida: {e}', exc_info=True)

@login_required
def perfil(request):
    pedidos = Pedido.objects.filter(usuario=request.user).prefetch_related('detalles__producto')
    # Tokens de descarga activos del usuario
    tokens_digitales = TokenDescarga.objects.filter(
        pedido__usuario=request.user
    ).select_related('producto', 'pedido').order_by('-fecha_creacion')
    return render(request, 'perfil.html', {
        'pedidos': pedidos,
        'tokens_digitales': tokens_digitales,
    })


@login_required
def mis_compras_digitales(request):
    tokens = TokenDescarga.objects.filter(
        pedido__usuario=request.user
    ).select_related('producto', 'pedido').order_by('-fecha_creacion')
    return render(request, 'mis_compras_digitales.html', {'tokens': tokens})

@login_required
def detalle_pedido(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)
    return render(request, 'detalle_pedido.html', {'pedido': pedido})

def buscar(request):
    query = request.GET.get('q', '')
    tag_query = request.GET.get('tag', '')
    productos = []
    categorias = Categoria.objects.filter(visible_navegacion=True)
    tags = Tag.objects.filter(activo=True)
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    banners = BannerFidelizacion.objects.filter(activo=True)
    
    if query:
        productos = Producto.objects.filter(
            nombre__icontains=query,
            activo=True
        )
    elif tag_query:
        productos = Producto.objects.filter(
            tags_adicionales__nombre__icontains=tag_query,
            activo=True
        ).distinct()
    
    return render(request, 'buscar.html', {
        'productos': productos,
        'query': query,
        'tag_query': tag_query,
        'categorias': categorias,
        'tags': tags,
        'config': config,
        'banners': banners
    })

def productos_por_tag(request, tag_nombre):
    # Decodificar caracteres especiales en la URL
    import urllib.parse
    tag_nombre = urllib.parse.unquote(tag_nombre)
    
    tag = get_object_or_404(Tag, nombre=tag_nombre, activo=True)
    
    # Buscar productos que tengan este tag tanto en tags_adicionales como en tags de categoría
    productos = Producto.objects.filter(
        activo=True
    ).filter(
        models.Q(tags_adicionales=tag) | models.Q(categoria__tags=tag)
    ).distinct()
    
    categorias = Categoria.objects.filter(visible_navegacion=True)
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    banners = BannerFidelizacion.objects.filter(activo=True)
    
    return render(request, 'productos.html', {
        'productos': productos,
        'tag': tag,
        'categorias': categorias,
        'config': config,
        'banners': banners
    })

@csrf_exempt
@require_POST
def subir_foto_temp(request):
    """Sube una foto temporal antes del checkout y devuelve su ID."""
    if not request.session.session_key:
        request.session.create()
    foto = request.FILES.get('foto')
    orden = int(request.POST.get('orden', 0))
    if not foto:
        return JsonResponse({'error': 'No se recibió foto'}, status=400)
    ft = FotoTemporal.objects.create(
        imagen=foto,
        session_key=request.session.session_key,
        orden=orden
    )
    return JsonResponse({'id': ft.id, 'ok': True})


def checkout(request):
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    return render(request, 'checkout.html', {'config': config})

@csrf_exempt
@require_POST
def procesar_pago(request):
    try:
        # Verificar que el contenido sea JSON
        if request.content_type != 'application/json':
            return JsonResponse({'error': 'Content-Type debe ser application/json'}, status=400)
            
        data = json.loads(request.body)
        carrito = data.get('carrito', [])
        datos_envio = data.get('datosEnvio', {})
        metodo_pago = data.get('metodoPago')
        email = datos_envio.get('email', '')
        
        import logging
        logger_pago = logging.getLogger(__name__)
        logger_pago.info(f'[PAGO] Request size: {len(request.body)} bytes, items: {len(carrito)}')
        for i, item in enumerate(carrito):
            fotos = item.get('fotos_personalizacion', [])
            logger_pago.info(f'[PAGO] Item {i}: {item.get("nombre","")} - fotos: {len(fotos)}')
        
        if not carrito:
            return JsonResponse({'error': 'Carrito vacío'}, status=400)
        if not metodo_pago:
            return JsonResponse({'error': 'Método de pago no seleccionado'}, status=400)
        if not email:
            return JsonResponse({'error': 'Email requerido'}, status=400)
        
        # Crear pedido
        total = sum(float(item['precio']) * int(item['cantidad']) for item in carrito)
        direccion_completa = datos_envio.get('direccion', '')
        if datos_envio.get('complemento'):
            direccion_completa += ', ' + datos_envio['complemento']
        pedido = Pedido.objects.create(
            usuario=request.user if request.user.is_authenticated else None,
            email_cliente=email,
            nombre_cliente=datos_envio.get('nombre', ''),
            apellido_cliente=datos_envio.get('apellido', ''),
            rut_cliente=datos_envio.get('rut', ''),
            telefono_cliente=datos_envio.get('telefonoEnvio') or datos_envio.get('telefono', ''),
            direccion_envio=direccion_completa,
            ciudad_envio=datos_envio.get('ciudad', ''),
            region_envio=datos_envio.get('region', ''),
            tipo_envio=datos_envio.get('tipoEnvio', ''),
            notas=datos_envio.get('notas', ''),
            total=total,
            estado='pendiente'
        )
        
        # Crear detalles del pedido y descontar stock
        for item in carrito:
            try:
                producto = Producto.objects.get(id=item['id'])
                # Construir texto de personalización incluyendo el nombre del item (variantes/opciones)
                personalizacion_texto = item.get('personalizacion', '') or ''
                nombre_item = item.get('nombre', '')
                nombre_producto_base = producto.nombre
                # Si el nombre del item tiene info extra (variantes/opciones), guardarla
                if nombre_item and nombre_item != nombre_producto_base:
                    extra = nombre_item[len(nombre_producto_base):].strip(' -')
                    if extra:
                        personalizacion_texto = (extra + ('\n' + personalizacion_texto if personalizacion_texto else ''))

                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    producto=producto,
                    cantidad=int(item['cantidad']),
                    precio=float(item['precio']),
                    personalizacion=personalizacion_texto
                )
                # Asociar fotos temporales al detalle
                import logging
                logger_fotos = logging.getLogger(__name__)
                foto_ids = item.get('foto_ids', [])
                logger_fotos.info(f'[FOTOS] Detalle {detalle.id} - foto_ids recibidos: {foto_ids}')
                for orden, foto_id in enumerate(foto_ids):
                    try:
                        ft = FotoTemporal.objects.get(id=foto_id)
                        ImagenPersonalizacion.objects.create(
                            detalle=detalle,
                            imagen=ft.imagen,
                            orden=orden
                        )
                        ft.delete()
                        logger_fotos.info(f'[FOTOS] Foto {foto_id} asociada OK')
                    except FotoTemporal.DoesNotExist:
                        logger_fotos.warning(f'[FOTOS] FotoTemporal {foto_id} no encontrada')
                # Descontar stock general
                producto.stock = max(0, producto.stock - int(item['cantidad']))
                producto.save(update_fields=['stock'])
                # Descontar stock de variante si el nombre incluye variante
                nombre = item.get('personalizacion', '') or item.get('nombre', '')
                from .models import VarianteValor
                for valor in VarianteValor.objects.filter(
                    atributo__producto=producto, activo=True
                ):
                    if valor.valor in item.get('nombre', ''):
                        valor.stock = max(0, valor.stock - int(item['cantidad']))
                        valor.save(update_fields=['stock'])
            except Producto.DoesNotExist:
                return JsonResponse({'error': f'Producto {item["id"]} no encontrado'}, status=400)
        
        # Procesar pago
        try:
            if metodo_pago == 'mercadopago':
                mp_service = MercadoPagoService()
                url_pago = mp_service.crear_pago(pedido, email)
                if url_pago:
                    return JsonResponse({'url': url_pago})
                else:
                    return JsonResponse({'error': 'Error al crear pago con MercadoPago'}, status=500)
            elif metodo_pago == 'transferencia':
                Pago.objects.create(
                    pedido=pedido,
                    metodo='transferencia',
                    estado='pendiente',
                    monto=pedido.total,
                )
                return JsonResponse({'url': f'/pago/transferencia/?pedido={pedido.id}'})
            else:
                return JsonResponse({'error': 'Método de pago no válido'}, status=400)
        except Exception as payment_error:
            return JsonResponse({'error': f'Error en pasarela: {str(payment_error)}'}, status=500)
        
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON inválido'}, status=400)
    except Exception as e:
        return JsonResponse({'error': f'Error interno: {str(e)}'}, status=500)

@csrf_exempt
def mercadopago_webhook(request):
    try:
        if request.method == 'GET':
            return HttpResponse('OK')
        if request.method != 'POST':
            return HttpResponse('OK')
        # Validar firma de MercadoPago si hay secret configurado
        mp_secret = os.environ.get('MERCADOPAGO_WEBHOOK_SECRET', '')
        if mp_secret:
            import hmac as hmac_lib
            import hashlib
            x_signature = request.headers.get('x-signature', '')
            x_request_id = request.headers.get('x-request-id', '')
            data_id = request.GET.get('data.id', '') or request.GET.get('id', '')
            parts = dict(p.split('=', 1) for p in x_signature.split(',') if '=' in p)
            ts = parts.get('ts', '')
            v1 = parts.get('v1', '')
            manifest = f'id:{data_id};request-id:{x_request_id};ts:{ts};'
            expected = hmac_lib.new(mp_secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
            if not hmac_lib.compare_digest(expected, v1):
                import logging
                logging.getLogger(__name__).warning('[MP] Firma de webhook invalida')
                return HttpResponse('OK')
        data = json.loads(request.body)
        import threading
        t = threading.Thread(target=_procesar_webhook_mp, args=(data,), daemon=False)
        t.start()
        return HttpResponse('OK')
    except Exception:
        return HttpResponse('OK')

def _procesar_webhook_mp(data):
    import logging
    logger = logging.getLogger(__name__)
    try:
        if data.get('type') != 'payment':
            return
        payment_id = data['data']['id']
        mp_service = MercadoPagoService()
        payment_info = mp_service.verificar_pago(payment_id)
        if not payment_info or payment_info.get('status') != 'approved':
            return
        external_reference = payment_info.get('external_reference', '')
        if not external_reference:
            return
        pedido_id = external_reference.replace('ORD-', '')
        try:
            pedido = Pedido.objects.get(id=pedido_id)
            pago, created = Pago.objects.get_or_create(
                pedido=pedido,
                defaults={
                    'metodo': 'mercadopago',
                    'monto': pedido.total,
                    'estado': 'pagado',
                    'fecha_pago': timezone.now(),
                    'id_transaccion': str(payment_id),
                    'datos_respuesta': payment_info
                }
            )
            if not created and pago.estado != 'pagado':
                pago.estado = 'pagado'
                pago.fecha_pago = timezone.now()
                pago.datos_respuesta = payment_info
                pago.save()
            if pedido.estado != 'procesando':
                pedido.estado = 'procesando'
                pedido.save()
            logger.info(f'[MP] Pago confirmado pedido #{pedido.id}')
            # Usar email_cliente del pedido como fuente principal
            email_comprador = (
                pedido.email_cliente
                or payment_info.get('payer', {}).get('email', '')
            )
            _enviar_digitales(pedido, email_comprador)
        except Pedido.DoesNotExist:
            logger.error(f'[MP] Pedido no encontrado: {pedido_id}')
    except Exception as e:
        logger.error(f'[MP] Error procesando webhook: {e}', exc_info=True)

def _enviar_digitales(pedido, email_pago):
    """Genera tokens de descarga y envia email con links al cliente via Resend."""
    import logging
    import secrets
    import resend
    from django.template.loader import render_to_string
    from datetime import timedelta
    from .models import TokenDescarga

    logger = logging.getLogger(__name__)
    logger.info(f'[DIGITAL] Inicio procesamiento pedido #{pedido.id}')

    email = pedido.email_cliente or email_pago
    if pedido.usuario and pedido.usuario.email:
        email = pedido.usuario.email

    logger.info(f'[DIGITAL] Email destino: {email}')

    if not email:
        logger.warning(f'[DIGITAL] Sin email para pedido #{pedido.id}')
        return

    digitales = [
        detalle.producto
        for detalle in pedido.detalles.select_related('producto').all()
        if detalle.producto.es_digital and detalle.producto.archivo_digital
    ]

    if not digitales:
        logger.info(f'[DIGITAL] Sin productos digitales en pedido #{pedido.id}')
        return

    items = []
    for producto in digitales:
        logger.info(f'[DIGITAL] Procesando producto: {producto.nombre}')

        token_obj = TokenDescarga.objects.filter(
            producto=producto, pedido=pedido, usado=False
        ).first()

        if not token_obj:
            token = secrets.token_urlsafe(32)
            token_obj = TokenDescarga.objects.create(
                producto=producto,
                pedido=pedido,
                token=token,
                fecha_expiracion=timezone.now() + timedelta(days=5),
                email_destino=email,
            )
            logger.info(f'[DIGITAL] Token creado: {token_obj.token[:8]}...')
        else:
            logger.info(f'[DIGITAL] Token existente reutilizado: {token_obj.token[:8]}...')

        site_url = os.environ.get('SITE_URL', 'https://www.mundomagie.cl')
        items.append({
            'nombre': producto.nombre,
            'url': f'{site_url}/descargar/{token_obj.token}/'
        })

    nombre_usuario = (
        pedido.usuario.get_full_name() or pedido.usuario.username
        if pedido.usuario else email.split('@')[0]
    )

    try:
        html = render_to_string('emails/descarga_digital.html', {
            'nombre_usuario': nombre_usuario,
            'productos': items,
            'pedido': pedido,
        })

        api_key = os.environ.get('RESEND_API_KEY', '')
        logger.info(f'[DIGITAL] RESEND_API_KEY presente: {bool(api_key)} longitud: {len(api_key)}')
        resend.api_key = api_key
        resultado = resend.Emails.send({
            'from': os.environ.get('RESEND_FROM_EMAIL', 'Mundo Magie <contacto@mundomagie.cl>'),
            'to': [email],
            'subject': f'Tu descarga digital - Mundo Magie (Pedido #{pedido.id})',
            'html': html,
        })
        logger.info(f'[DIGITAL] Resend resultado: {resultado}')
        logger.info(f'[DIGITAL] Email enviado correctamente a {email}')
        # Marcar pedido como entregado si todos los productos son digitales
        todos_digitales = not pedido.detalles.filter(producto__es_digital=False).exists()
        if todos_digitales:
            pedido.estado = 'entregado'
            pedido.save(update_fields=['estado'])
            logger.info(f'[DIGITAL] Pedido #{pedido.id} marcado como entregado')
    except Exception as e:
        logger.error(f'[DIGITAL] Error enviando email pedido #{pedido.id}: {e}', exc_info=True)


def pago_exitoso(request):
    pedido = None
    external_ref = request.GET.get('external_reference', '')
    if external_ref.startswith('ORD-'):
        try:
            pedido = Pedido.objects.get(id=external_ref.replace('ORD-', ''))
        except Pedido.DoesNotExist:
            pass
    return render(request, 'pago_exitoso.html', {'pedido': pedido})


def descargar_digital(request, token):
    import logging
    import mimetypes
    import re
    import cloudinary
    import cloudinary.uploader
    logger = logging.getLogger(__name__)

    td = get_object_or_404(TokenDescarga, token=token)

    if not td.esta_vigente():
        logger.warning(f'[DESCARGA] Token expirado o usado: {token[:8]}...')
        return render(request, 'descarga_expirada.html', {'pedido': td.pedido})

    archivo = td.producto.archivo_digital
    if not archivo:
        logger.error(f'[DESCARGA] Archivo no existe para producto {td.producto.id}')
        return render(request, 'descarga_expirada.html', {'pedido': td.pedido})

    try:
        nombre_archivo = archivo.name.split('/')[-1]
        # Usar API de Cloudinary para obtener URL temporal autenticada
        resultado = cloudinary.uploader.explicit(
            archivo.name,
            type='upload',
            resource_type='raw',
        )
        url_directa = resultado.get('secure_url', '')

        import requests as req_lib
        resp = req_lib.get(url_directa, timeout=60, stream=True)
        resp.raise_for_status()

        td.usado = True
        td.save(update_fields=['usado'])

        content_type, _ = mimetypes.guess_type(nombre_archivo)
        content_type = content_type or 'application/octet-stream'
        response = HttpResponse(content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
        for chunk in resp.iter_content(chunk_size=8192):
            response.write(chunk)
        logger.info(f'[DESCARGA] Entregado: {nombre_archivo}')
        return response

    except Exception as e:
        logger.error(f'[DESCARGA] Error: {e}', exc_info=True)
        return render(request, 'descarga_expirada.html', {'pedido': td.pedido})

@login_required
@require_POST
def regenerar_token(request, token_id):
    import secrets
    from datetime import timedelta
    td = get_object_or_404(TokenDescarga, id=token_id, pedido__usuario=request.user)
    td.token = secrets.token_urlsafe(32)
    td.usado = False
    td.fecha_expiracion = timezone.now() + timedelta(days=5)
    td.save()
    messages.success(request, 'Nuevo link de descarga generado.')
    return redirect('mis_compras_digitales')


def pago_fallido(request):
    return render(request, 'pago_fallido.html')

def pago_pendiente(request):
    return render(request, 'pago_pendiente.html')

@login_required
def generar_link_pago(request, pedido_id):
    if not request.user.is_staff:
        return redirect('home')
    pedido = get_object_or_404(Pedido, id=pedido_id)
    error = None
    link = None
    try:
        mp_service = MercadoPagoService()
        link = mp_service.crear_pago(pedido, pedido.email_cliente or 'cliente@mundomagie.cl')
    except Exception as e:
        error = str(e)
    return render(request, 'admin/link_pago.html', {
        'pedido': pedido,
        'link': link,
        'error': error,
    })


def transferencia_exitosa(request):
    pedido = None
    pedido_id = request.GET.get('pedido')
    if pedido_id:
        try:
            pedido = Pedido.objects.get(id=pedido_id)
        except Pedido.DoesNotExist:
            pass
    contacto = Contacto.objects.filter(activo=True).first()
    return render(request, 'transferencia_exitosa.html', {'pedido': pedido, 'contacto': contacto})


def validar_cupon(request):
    codigo = request.GET.get('codigo', '').strip().upper()
    producto_id = request.GET.get('producto_id')
    if not codigo:
        return JsonResponse({'ok': False, 'error': 'Ingresa un código'})
    try:
        descuento = Descuento.objects.get(codigo__iexact=codigo)
        if not descuento.es_valido():
            return JsonResponse({'ok': False, 'error': 'Cupón no válido o expirado'})
        return JsonResponse({
            'ok': True,
            'tipo': descuento.tipo,
            'valor': float(descuento.valor),
            'aplica_a': descuento.aplica_a,
            'nombre': descuento.nombre,
            'productos_ids': list(descuento.productos.values_list('id', flat=True)),
            'categorias_ids': list(descuento.categorias.values_list('id', flat=True)),
        })
    except Descuento.DoesNotExist:
        return JsonResponse({'ok': False, 'error': 'Cupón no encontrado'})


def portafolio(request):
    proyectos = ProyectoPortafolio.objects.filter(activo=True)
    categorias_usadas = proyectos.values_list('categoria', flat=True).distinct()
    categorias_disponibles = [
        (k, v) for k, v in ProyectoPortafolio.CATEGORIAS if k in categorias_usadas
    ]
    return render(request, 'portafolio.html', {
        'proyectos': proyectos,
        'categorias_disponibles': categorias_disponibles,
    })


@login_required
def configurador(request):
    if not request.user.is_staff:
        return redirect('home')
    config = ConfiguracionSitio.objects.filter(activo=True).first()
    footer = FooterConfig.objects.filter(activo=True).first()
    sobre_mi = SobreMi.objects.filter(activo=True).first()
    contacto = Contacto.objects.filter(activo=True).first()
    agenda_mes = AgendaMes.objects.filter(activo=True).select_related('producto').first()
    productos_lista = Producto.objects.filter(activo=True).values('id', 'nombre')
    orden_obj = OrdenHome.objects.first()
    SECCIONES_DEFAULT = ['slideshow', 'banners', 'recien_llegados', 'categorias', 'agenda_mes', 'instagram']
    orden_secciones = orden_obj.orden if orden_obj and orden_obj.orden else SECCIONES_DEFAULT
    return render(request, 'configurador.html', {
        'config': config,
        'footer': footer,
        'sobre_mi': sobre_mi,
        'contacto': contacto,
        'agenda_mes': agenda_mes,
        'productos_lista': productos_lista,
        'orden_secciones': orden_secciones,
        'secciones_labels': {
            'slideshow': 'Slideshow',
            'banners': 'Banners de confianza',
            'recien_llegados': 'Recién llegados',
            'categorias': 'Secciones de categorías',
            'agenda_mes': 'Agenda del Mes',
            'instagram': 'Instagram',
        },
    })


@login_required
def preview_home(request):
    """Vista del home sin X-Frame-Options para el iframe del configurador."""
    if not request.user.is_staff:
        return redirect('home')
    response = home(request)
    response['X-Frame-Options'] = 'SAMEORIGIN'
    return response


@login_required
@require_POST
def configurador_guardar(request):
    if not request.user.is_staff:
        return JsonResponse({'ok': False}, status=403)
    try:
        data = json.loads(request.body)
        seccion = data.get('seccion')

        if seccion == 'colores':
            config, _ = ConfiguracionSitio.objects.get_or_create(activo=True)
            for campo in ['color_primario', 'color_secundario', 'color_fondo', 'color_banner', 'color_cards', 'color_hover', 'color_nav']:
                if campo in data:
                    setattr(config, campo, data[campo])
            if 'mensaje_envio' in data:
                config.mensaje_envio = data['mensaje_envio']
            config.save()

        elif seccion == 'footer':
            footer, _ = FooterConfig.objects.get_or_create(activo=True)
            for campo in ['color_fondo', 'color_texto', 'color_enlaces', 'color_hover', 'color_redes']:
                if campo in data:
                    setattr(footer, campo, data[campo])
            footer.save()

        elif seccion == 'sobre_mi':
            obj, _ = SobreMi.objects.get_or_create(activo=True)
            if 'titulo' in data: obj.titulo = data['titulo']
            if 'contenido' in data: obj.contenido = data['contenido']
            obj.save()

        elif seccion == 'contacto':
            obj, _ = Contacto.objects.get_or_create(activo=True)
            for campo in ['titulo', 'telefono', 'email', 'direccion', 'horarios']:
                if campo in data:
                    setattr(obj, campo, data[campo])
            obj.save()

        elif seccion == 'whatsapp':
            obj, _ = Contacto.objects.get_or_create(activo=True)
            if 'whatsapp' in data:
                obj.whatsapp = data['whatsapp']
            if 'whatsapp_mensaje' in data:
                obj.whatsapp_mensaje = data['whatsapp_mensaje']
            obj.save()

        elif seccion == 'seo':
            config, _ = ConfiguracionSitio.objects.get_or_create(activo=True)
            for campo in ['seo_titulo', 'seo_descripcion', 'moneda_simbolo']:
                if campo in data:
                    setattr(config, campo, data[campo])
            config.save()

        elif seccion == 'orden_home':
            orden = data.get('orden', [])
            obj, _ = OrdenHome.objects.get_or_create(id=1)
            obj.orden = orden
            obj.save()

        elif seccion == 'agenda_mes':
            agenda, _ = AgendaMes.objects.get_or_create(activo=True)
            for campo in ['badge', 'subtitulo', 'color_fondo', 'color_texto',
                          'imagen_posicion', 'imagen_padding', 'texto_btn_ver', 'texto_btn_carrito']:
                if campo in data:
                    setattr(agenda, campo, data[campo])
            if 'producto_id' in data and data['producto_id']:
                try:
                    agenda.producto = Producto.objects.get(id=int(data['producto_id']))
                except Producto.DoesNotExist:
                    pass
            agenda.save()

        return JsonResponse({'ok': True})
    except Exception as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=500)

@login_required
def debug_config(request):
    if not request.user.is_staff:
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden()
    import os
    config = {
        'CLOUDINARY_CLOUD_NAME': os.environ.get('CLOUDINARY_CLOUD_NAME', 'NO CONFIGURADO'),
        'CLOUDINARY_API_KEY_END': os.environ.get('CLOUDINARY_API_KEY', '')[-4:],
        'FLOW_API_KEY': bool(os.environ.get('FLOW_API_KEY', '')),
        'FLOW_SECRET_KEY': bool(os.environ.get('FLOW_SECRET_KEY', '')),
        'MERCADOPAGO_ACCESS_TOKEN_END': os.environ.get('MERCADOPAGO_ACCESS_TOKEN', '')[-4:],
        'MERCADOPAGO_SANDBOX': os.environ.get('MERCADOPAGO_SANDBOX', 'Not set'),
        'SITE_URL': os.environ.get('SITE_URL', 'Not set'),
        'DEBUG': os.environ.get('DEBUG', 'Not set'),
        'RAILWAY_ENVIRONMENT': os.environ.get('RAILWAY_ENVIRONMENT', 'Not set')
    }
    # Mostrar tokens activos
    tokens = list(TokenDescarga.objects.order_by('-fecha_creacion')[:5].values(
        'token', 'usado', 'fecha_expiracion', 'producto__nombre', 'pedido__id'
    ))
    config['tokens_recientes'] = [{
        'token': t['token'][:12] + '...',
        'usado': t['usado'],
        'expiracion': str(t['fecha_expiracion']),
        'producto': t['producto__nombre'],
        'pedido': t['pedido__id'],
        'url': f"/descargar/{t['token']}/"
    } for t in tokens]
    return JsonResponse(config)

@csrf_exempt
@require_POST
def verificar_digitales(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'digitales': []})
    ids = [int(i) for i in data.get('ids', []) if str(i).isdigit()][:50]
    digitales = list(Producto.objects.filter(id__in=ids, es_digital=True).values_list('id', flat=True))
    return JsonResponse({'digitales': digitales})

def obtener_imagen_producto(request, producto_id):
    try:
        producto = Producto.objects.get(id=producto_id)
        img = producto.imagen_principal
        if not img:
            return JsonResponse({'imagen': None})
        return JsonResponse({'imagen': img.url})
    except Producto.DoesNotExist:
        return JsonResponse({'imagen': None})
    except Exception as e:
        import logging
        logging.error(f'Error obteniendo imagen: {str(e)}')
        return JsonResponse({'imagen': None})


def obtener_imagenes_producto(request, producto_id):
    try:
        producto = Producto.objects.get(id=producto_id)
        imagenes = []
        for img in producto.imagenes.all():
            if img.imagen:
                imagenes.append({
                    'id': img.id,
                    'url': img.imagen.url,
                    'orden': img.orden,
                    'es_principal': img.es_principal,
                })
        return JsonResponse({'imagenes': imagenes})
    except Producto.DoesNotExist:
        return JsonResponse({'imagenes': []})


@login_required
def variantes_datos(request, producto_id):
    """Retorna datos de variantes guardados para poblar la tabla en el admin."""
    if not request.user.is_staff:
        return JsonResponse({}, status=403)
    from .models import VarianteAtributo
    try:
        producto = Producto.objects.get(id=producto_id)
        data = {}
        for atributo in producto.atributos.prefetch_related('valores__imagen_producto').all():
            valores_data = {}
            for v in atributo.valores.all():
                valores_data[v.valor] = {
                    'stock': v.stock,
                    'precio': float(v.precio),
                    'imagen_id': v.imagen_producto_id or '',
                    'imagen_url': v.imagen_producto.imagen.url if v.imagen_producto and v.imagen_producto.imagen else '',
                }
            data[atributo.nombre] = valores_data
        return JsonResponse(data)
    except Producto.DoesNotExist:
        return JsonResponse({})

@login_required
def admin_busqueda_global(request):
    """API de búsqueda global para el panel admin."""
    if not request.user.is_staff:
        return JsonResponse([], safe=False, status=403)
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse([], safe=False)
    from django.contrib.auth.models import User as AuthUser
    resultados = []
    # Productos
    for p in Producto.objects.filter(nombre__icontains=q)[:5]:
        resultados.append({'tipo': 'Producto', 'label': p.nombre, 'url': f'/admin/productos/producto/{p.id}/change/'})
    # Categorías
    for c in Categoria.objects.filter(nombre__icontains=q)[:3]:
        resultados.append({'tipo': 'Categoría', 'label': c.nombre, 'url': f'/admin/productos/categoria/{c.id}/change/'})
    # Pedidos
    for ped in Pedido.objects.filter(id__icontains=q)[:3]:
        resultados.append({'tipo': 'Pedido', 'label': f'Pedido #{ped.id} — {ped.estado}', 'url': f'/admin/productos/pedido/{ped.id}/change/'})
    # Usuarios
    for u in AuthUser.objects.filter(username__icontains=q)[:3]:
        resultados.append({'tipo': 'Usuario', 'label': u.username, 'url': f'/admin/auth/user/{u.id}/change/'})
    return JsonResponse(resultados, safe=False)


@csrf_exempt
@require_POST
def calcular_envio(request):
    try:
        data = json.loads(request.body)
        region = data.get('region')
        ciudad = data.get('ciudad')
        direccion = data.get('direccion')
        peso = data.get('peso', 1)
        
        # Token de Starken desde variables de entorno
        starken_token = os.environ.get('STARKEN_TOKEN')
        
        if not starken_token:
            return JsonResponse({
                'starken': 3500,  # Precio fijo si no hay token
                'bluexpress': 4200
            })
        
        # Calcular envío con Starken
        starken_precio = calcular_starken(region, ciudad, direccion, peso, starken_token)
        
        # BlueExpress (simulado por ahora)
        bluexpress_precio = int(starken_precio * 1.2) if starken_precio else 4200
        
        return JsonResponse({
            'starken': starken_precio,
            'bluexpress': bluexpress_precio
        })
        
    except Exception as e:
        return JsonResponse({
            'starken': 3500,  # Fallback
            'bluexpress': 4200
        })

def calcular_starken(region, ciudad, direccion, peso, token):
    try:
        # API de Starken para cotización
        url = 'https://api.starken.cl/v1/cotizacion'
        
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'origen': {
                'region': 'Metropolitana',
                'ciudad': 'Santiago',
                'direccion': 'Av. Providencia 1234'
            },
            'destino': {
                'region': region,
                'ciudad': ciudad,
                'direccion': direccion
            },
            'paquete': {
                'peso': peso,
                'largo': 30,
                'ancho': 20,
                'alto': 10
            }
        }
        
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            return data.get('precio', 3500)
        else:
            return 3500  # Precio por defecto
            
    except Exception as e:
        return 3500  # Precio por defecto en caso de error

