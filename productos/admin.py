from django.contrib import admin
from django.contrib.admin import AdminSite
from django import forms
from django.db import models
from django.core.files.base import ContentFile
from django.shortcuts import render
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils import timezone
from django.contrib.auth.models import User
from django.contrib.admin.models import LogEntry
from PIL import Image
import io
from .models import Producto, Categoria, Tag, Slide, ConfiguracionSitio, SeccionCategoria, BannerFidelizacion, FooterConfig, SobreMi, Contacto, Informacion, Suscripcion, RedSocial, ImagenProducto, OpcionProducto, Pago, Pedido, DetallePedido, ImagenPersonalizacion, InstagramConfig, ProyectoPortafolio, VarianteAtributo, VarianteValor, Descuento, ImagenInterior, Resena, AgendaMes
from .widgets import ColorPickerWidget
from .image_widgets import DragDropImageWidget


class MundoMagieAdminSite(AdminSite):
    def index(self, request, extra_context=None):
        ahora = timezone.now()
        inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ventas_mes = Pedido.objects.filter(
            fecha__gte=inicio_mes
        ).aggregate(total=models.Sum('total'))['total'] or 0

        extra_context = extra_context or {}
        extra_context['kpi'] = {
            'productos': Producto.objects.filter(activo=True).count(),
            'pedidos_pendientes': Pedido.objects.filter(estado='pendiente').count(),
            'ventas_mes': ventas_mes,
            'clientes': User.objects.filter(is_staff=False).count(),
            'resenas_pendientes': Resena.objects.filter(aprobada=False).count(),
        }
        extra_context['admin_log'] = LogEntry.objects.select_related(
            'content_type', 'user'
        ).order_by('-action_time')[:12]
        return super().index(request, extra_context)


# Reemplazar el site por defecto
admin.site.__class__ = MundoMagieAdminSite


class QuillWidget(forms.Textarea):
    def render(self, name, value, attrs=None, renderer=None):
        textarea = super().render(name, value, attrs, renderer)
        uid = attrs.get('id', name)
        html = f"""
        {textarea}
        <div id="quill_wrap_{uid}" style="position:relative;">
            <div id="quill_{uid}" style="height:200px;border:1px solid #ccc;border-radius:4px 4px 0 0;background:#fff;font-size:14px;overflow-y:auto;"></div>
            <div id="quill_resize_{uid}"
                style="height:8px;background:#e9ecef;border:1px solid #ccc;border-top:none;border-radius:0 0 4px 4px;
                       cursor:ns-resize;display:flex;align-items:center;justify-content:center;user-select:none;"
                title="Arrastra para expandir">
                <span style="color:#aaa;font-size:10px;letter-spacing:2px;">&#9776;</span>
            </div>
        </div>
        <link href="https://cdn.quilljs.com/1.3.7/quill.snow.css" rel="stylesheet">
        <script src="https://cdn.quilljs.com/1.3.7/quill.min.js"></script>
        <script>
        (function(){{
            var textarea = document.getElementById('{uid}');
            textarea.style.display = 'none';
            var quill = new Quill('#quill_{uid}', {{
                theme: 'snow',
                modules: {{
                    toolbar: [
                        ['bold','italic','underline','strike'],
                        [{{'list':'ordered'}},{{'list':'bullet'}}],
                        [{{'size':['small',false,'large','huge']}}],
                        ['link'],
                        ['clean']
                    ]
                }}
            }});
            if (textarea.value) {{
                quill.root.innerHTML = textarea.value;
            }}
            quill.on('text-change', function() {{
                textarea.value = quill.root.innerHTML;
            }});
            var form = textarea.closest('form');
            if (form) {{
                form.addEventListener('submit', function() {{
                    textarea.value = quill.root.innerHTML;
                }});
            }}
            // Resize handle
            var handle = document.getElementById('quill_resize_{uid}');
            var editorEl = document.getElementById('quill_{uid}');
            var startY, startH;
            handle.addEventListener('mousedown', function(e) {{
                startY = e.clientY;
                startH = editorEl.offsetHeight;
                e.preventDefault();
                function onMove(e) {{
                    var newH = Math.max(100, startH + (e.clientY - startY));
                    editorEl.style.height = newH + 'px';
                }}
                function onUp() {{
                    document.removeEventListener('mousemove', onMove);
                    document.removeEventListener('mouseup', onUp);
                }}
                document.addEventListener('mousemove', onMove);
                document.addEventListener('mouseup', onUp);
            }});
        }})();
        </script>
        """
        return mark_safe(html)


def validar_tamano_imagen(imagen):
    if imagen and hasattr(imagen, 'size') and imagen.size > 10 * 1024 * 1024:
        raise forms.ValidationError('La imagen no puede superar 10 MB. Por favor comprime la imagen antes de subirla.')


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = '__all__'
        widgets = {
            'descripcion': QuillWidget(attrs={'rows': 4}),
        }

    def clean_imagen(self):
        imagen = self.cleaned_data.get('imagen')
        validar_tamano_imagen(imagen)
        return imagen


def comprimir_imagen(imagen, max_kb=4000, max_px=1920):
    """Comprime una imagen a menos de max_kb KB y max_px px de ancho."""
    img = Image.open(imagen)
    if img.mode in ('RGBA', 'P'):
        img = img.convert('RGB')
    # Redimensionar si es muy grande
    if img.width > max_px or img.height > max_px:
        img.thumbnail((max_px, max_px), Image.LANCZOS)
    # Comprimir hasta que quepa
    quality = 85
    while quality >= 40:
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG', quality=quality, optimize=True)
        if buffer.tell() <= max_kb * 1024:
            break
        quality -= 10
    buffer.seek(0)
    nombre = imagen.name.rsplit('.', 1)[0] + '.jpg'
    return ContentFile(buffer.read(), name=nombre)

@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'color', 'activo']
    list_editable = ['color', 'activo']
    search_fields = ['nombre']
    list_filter = ['activo']

@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'categoria_madre', 'visible_navegacion']
    list_editable = ['visible_navegacion']
    list_filter = ['visible_navegacion', 'categoria_madre']
    search_fields = ['nombre']
    filter_horizontal = ['tags']

class ImagenProductoInline(admin.TabularInline):
    model = ImagenProducto
    extra = 0
    fields = ['orden', 'imagen', 'es_principal', 'preview']
    readonly_fields = ['preview']
    ordering = ['orden']
    template = 'admin/imagenproducto_inline.html'

    def preview(self, obj):
        if obj.imagen:
            return format_html(
                '<img src="{}" style="width:80px;height:80px;object-fit:cover;border-radius:6px;border:2px solid #ddd;">',
                obj.imagen.url
            )
        return ''
    preview.short_description = 'Vista previa'

    class Media:
        css = {'all': ('admin/css/dragdrop-image.css', 'admin/css/inline-images.css')}
        js = ('admin/js/sortable-images.js',)


class ImagenInteriorInline(admin.TabularInline):
    model = ImagenInterior
    extra = 0
    fields = ['orden', 'imagen', 'preview']
    readonly_fields = ['preview']
    ordering = ['orden']
    verbose_name = 'Página de interior'
    verbose_name_plural = '📖 Imágenes de Interior (Flipbook)'

    def preview(self, obj):
        if obj.imagen:
            return format_html(
                '<img src="{}" style="width:80px;height:80px;object-fit:cover;border-radius:6px;border:2px solid #ddd;">',
                obj.imagen.url
            )
        return ''
    preview.short_description = 'Vista previa'


class VarianteValorInline(admin.TabularInline):
    model = VarianteValor
    extra = 1
    fields = ['valor', 'precio', 'stock', 'activo', 'orden']


@admin.register(VarianteAtributo)
class VarianteAtributoAdmin(admin.ModelAdmin):
    list_display = ['producto', 'nombre', 'valores_texto', 'orden']
    list_filter = ['producto']
    search_fields = ['nombre', 'producto__nombre']
    inlines = [VarianteValorInline]
    fields = ['producto', 'nombre', 'valores_texto', 'orden']
    help_texts = {
        'valores_texto': 'Escribe los valores separados por coma. Ej: S, M, L, XL'
    }


class VarianteAtributoInline(admin.TabularInline):
    model = VarianteAtributo
    extra = 1
    fields = ['nombre', 'valores_texto', 'orden']
    verbose_name = 'Variante'
    verbose_name_plural = 'Variantes (ej: Talla: S, M, L)'

    class Media:
        css = {'all': ('admin/css/variantes.css',)}


class OpcionProductoInline(admin.TabularInline):
    model = OpcionProducto
    extra = 1
    fields = ['nombre', 'precio', 'orden']

@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    form = ProductoForm
    list_display = ['nombre', 'mostrar_categoria', 'mostrar_tags', 'precio', 'stock', 'activo', 'fecha_creacion']
    list_filter = ['categoria', 'activo', 'permite_personalizacion', 'fecha_creacion', 'tags_adicionales']
    search_fields = ['nombre', 'descripcion']
    list_editable = ['precio', 'stock', 'activo']
    inlines = [ImagenProductoInline, ImagenInteriorInline, VarianteAtributoInline, OpcionProductoInline]
    filter_horizontal = ['tags_adicionales', 'categoria']
    actions = ['asignar_etiquetas', 'asignar_categoria']

    fieldsets = (
        ('Información Básica', {
            'fields': ('nombre', 'precio', 'stock', 'activo', 'imagen', 'imagen_url', 'categoria', 'tags_adicionales', 'es_digital', 'archivo_digital')
        }),
        ('Descripción', {
            'fields': ('descripcion',),
        }),
        ('Personalización', {
            'fields': ('permite_personalizacion', 'texto_personalizacion', 'placeholder_personalizacion', 'permite_foto', 'texto_foto', 'placeholder_foto'),
        }),
        ('Google Shopping', {
            'fields': ('sincronizar_google', 'marca', 'mpn', 'condicion', 'google_category'),
            'classes': ('collapse',),
            'description': 'Configuración para Google Shopping. La categoría de Google mejora el posicionamiento.'
        }),
    )

    def mostrar_categoria(self, obj):
        cats = obj.categoria.all()
        if not cats:
            return '-'
        html = ''
        for cat in cats:
            html += f'<span title="{cat.descripcion or cat.nombre}" style="background:#e8f4fd;color:#1a6fa8;padding:2px 8px;border-radius:10px;font-size:0.75rem;margin-right:3px;display:inline-block;">{cat.nombre}</span>'
        return format_html(html)
    mostrar_categoria.short_description = 'Categorías'
    mostrar_categoria.allow_tags = True

    def mostrar_tags(self, obj):
        tags = obj.tags_adicionales.filter(activo=True)
        if not tags:
            return '-'
        html = ''
        for tag in tags:
            html += f'<span title="Tag: {tag.nombre}" style="background:{tag.color};color:#fff;padding:2px 8px;border-radius:10px;font-size:0.75rem;margin-right:3px;display:inline-block;">{tag.nombre}</span>'
        return format_html(html)
    mostrar_tags.short_description = 'Etiquetas'
    mostrar_tags.allow_tags = True

    def save_model(self, request, obj, form, change):
        # Comprimir imagen principal si supera 9MB antes de subir a Cloudinary
        imagen = request.FILES.get('imagen')
        if imagen and imagen.size > 9 * 1024 * 1024:
            try:
                obj.imagen = comprimir_imagen(imagen)
            except Exception:
                pass
        # Comprimir PDF digital si supera 9MB antes de subir a Cloudinary
        archivo = request.FILES.get('archivo_digital')
        if archivo and archivo.name.lower().endswith('.pdf') and archivo.size > 9 * 1024 * 1024:
            try:
                import pikepdf
                from django.core.files.uploadedfile import InMemoryUploadedFile
                from django.contrib import messages
                contenido = archivo.read()
                entrada = io.BytesIO(contenido)
                salida = io.BytesIO()
                with pikepdf.open(entrada) as pdf:
                    pdf.save(salida, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
                salida.seek(0)
                tam_nuevo = salida.getbuffer().nbytes
                if tam_nuevo <= 10 * 1024 * 1024:
                    obj.archivo_digital = InMemoryUploadedFile(
                        salida, None, archivo.name,
                        'application/pdf', tam_nuevo, None
                    )
                else:
                    messages.error(
                        request,
                        f'El PDF pesa {archivo.size // (1024*1024)} MB y tras comprimir quedó en '
                        f'{tam_nuevo // (1024*1024)} MB. Cloudinary acepta máximo 10 MB. '
                        f'Por favor reduce el tamaño del PDF antes de subirlo.'
                    )
                    obj.archivo_digital = obj.__class__.objects.filter(pk=obj.pk).values_list('archivo_digital', flat=True).first()
            except Exception:
                pass
        super().save_model(request, obj, form, change)
        imagenes = request.FILES.getlist('imagenes_bulk')
        if not imagenes:
            return
        # Leer orden personalizado si existe
        orden_str = request.POST.get('imagenes_bulk_orden', '')
        if orden_str:
            try:
                indices = [int(x) for x in orden_str.split(',')]
                imagenes = [imagenes[i] for i in indices if i < len(imagenes)]
            except Exception:
                pass
        ultimo_orden = obj.imagenes.aggregate(max_orden=models.Max('orden'))['max_orden'] or 0
        for i, imagen in enumerate(imagenes):
            try:
                imagen_comprimida = comprimir_imagen(imagen)
            except Exception:
                imagen_comprimida = imagen
            ImagenProducto.objects.create(
                producto=obj,
                imagen=imagen_comprimida,
                orden=ultimo_orden + i + 1,
                es_principal=(i == 0 and not obj.imagenes.filter(es_principal=True).exists())
            )

    def save_formset(self, request, form, formset, change):
        if formset.model == ImagenProducto:
            instances = formset.save(commit=False)
            for obj in instances:
                if obj.imagen and hasattr(obj.imagen, 'file') and not isinstance(obj.imagen.file, bytes):
                    try:
                        f = obj.imagen.file
                        if hasattr(f, 'size') and f.size > 9 * 1024 * 1024:
                            f.seek(0)
                            obj.imagen = comprimir_imagen(f)
                    except Exception:
                        pass
                obj.save()
            formset.save_m2m()
        else:
            formset.save()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        import json as _json
        for key, value in request.POST.items():
            if 'valores_extra' in key and value:
                try:
                    prefix = key.replace('-valores_extra', '')
                    extras = _json.loads(value)
                    atributo = form.instance.atributos.filter(
                        nombre=request.POST.get(f'{prefix}-nombre', '')
                    ).first()
                    if not atributo:
                        continue
                    for val_nombre, datos in extras.items():
                        valor_obj = atributo.valores.filter(valor=val_nombre).first()
                        if valor_obj:
                            valor_obj.stock = int(datos.get('stock', 0))
                            valor_obj.precio = float(datos.get('precio', 0))
                            imagen_id = datos.get('imagen_id')
                            if imagen_id:
                                try:
                                    valor_obj.imagen_producto_id = int(imagen_id)
                                except (ValueError, TypeError):
                                    pass
                            else:
                                valor_obj.imagen_producto = None
                            valor_obj.save()
                except Exception:
                    continue

    def asignar_etiquetas(self, request, queryset):
        if 'aplicar' in request.POST:
            tag_ids = request.POST.getlist('tags_seleccionados')
            modo = request.POST.get('modo', 'agregar')
            tags = Tag.objects.filter(id__in=tag_ids)
            for producto in queryset:
                if modo == 'reemplazar':
                    producto.tags_adicionales.set(tags)
                else:
                    producto.tags_adicionales.add(*tags)
            self.message_user(request, f'Etiquetas asignadas a {queryset.count()} producto(s).')
            return
        return render(request, 'admin/asignar_etiquetas.html', {
            'productos': queryset,
            'tags': Tag.objects.filter(activo=True),
            'action_checkbox_name': admin.helpers.ACTION_CHECKBOX_NAME,
        })
    asignar_etiquetas.short_description = '🏷️ Asignar etiquetas'

    def asignar_categoria(self, request, queryset):
        if 'aplicar' in request.POST:
            cat_id = request.POST.get('categoria_seleccionada')
            modo = request.POST.get('modo', 'agregar')
            if cat_id:
                categoria = Categoria.objects.get(id=cat_id)
                for producto in queryset:
                    if modo == 'reemplazar':
                        producto.categoria.set([categoria])
                    else:
                        producto.categoria.add(categoria)
                self.message_user(request, f'Categoría asignada a {queryset.count()} producto(s).')
            return
        return render(request, 'admin/asignar_categoria.html', {
            'productos': queryset,
            'categorias': Categoria.objects.all(),
            'action_checkbox_name': admin.helpers.ACTION_CHECKBOX_NAME,
        })
    asignar_categoria.short_description = '📂 Asignar categoría'

@admin.register(Slide)
class SlideAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    ordering = ['orden']
    
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == 'imagen':
            kwargs['widget'] = DragDropImageWidget
        return super().formfield_for_dbfield(db_field, request, **kwargs)

class ConfiguracionSitioForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionSitio
        fields = '__all__'
        widgets = {
            'color_primario': ColorPickerWidget(),
            'color_secundario': ColorPickerWidget(),
            'color_fondo': ColorPickerWidget(),
            'color_banner': ColorPickerWidget(),
            'color_cards': ColorPickerWidget(),
            'color_hover': ColorPickerWidget(),
        }

@admin.register(ConfiguracionSitio)
class ConfiguracionSitioAdmin(admin.ModelAdmin):
    form = ConfiguracionSitioForm
    list_display = ['mensaje_envio', 'activo']
    list_editable = ['activo']
    fieldsets = (
        ('Mensaje', {
            'fields': ('mensaje_envio', 'activo')
        }),
        ('Colores del Sitio', {
            'fields': (('color_primario', 'color_secundario'), ('color_fondo', 'color_banner'), ('color_cards', 'color_hover')),
            'description': 'Haz clic en los cuadros de color para abrir el selector de colores. Los cambios se aplicarán inmediatamente en el sitio.'
        }),
    )
    
    def has_add_permission(self, request):
        return not ConfiguracionSitio.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True

class BannerFidelizacionForm(forms.ModelForm):
    class Meta:
        model = BannerFidelizacion
        fields = '__all__'
        widgets = {
            'color_icono': ColorPickerWidget(),
            'color_texto': ColorPickerWidget(),
            'color_fondo': ColorPickerWidget(),
        }

@admin.register(BannerFidelizacion)
class BannerFidelizacionAdmin(admin.ModelAdmin):
    form = BannerFidelizacionForm
    list_display = ['titulo', 'icono', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    ordering = ['orden']
    fieldsets = (
        ('Contenido', {
            'fields': ('titulo', 'descripcion', 'icono', 'orden', 'activo')
        }),
        ('Colores', {
            'fields': (('color_icono', 'color_texto'), 'color_fondo'),
            'description': 'Personaliza los colores del banner. Haz clic en los cuadros para abrir el selector de colores.'
        }),
    )
    
    class Media:
        css = {
            'all': ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css',)
        }

class FooterConfigForm(forms.ModelForm):
    class Meta:
        model = FooterConfig
        fields = '__all__'
        widgets = {
            'color_fondo': ColorPickerWidget(),
            'color_texto': ColorPickerWidget(),
            'color_enlaces': ColorPickerWidget(),
            'color_hover': ColorPickerWidget(),
            'color_redes': ColorPickerWidget(),
        }

@admin.register(FooterConfig)
class FooterConfigAdmin(admin.ModelAdmin):
    form = FooterConfigForm
    list_display = ['color_fondo', 'activo']
    
    def has_add_permission(self, request):
        return not FooterConfig.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True

@admin.register(SobreMi)
class SobreMiAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'activo']
    fields = ['titulo', 'contenido', 'activo']
    
    def has_add_permission(self, request):
        return not SobreMi.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True

@admin.register(Contacto)
class ContactoAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'telefono', 'email', 'activo']
    fields = ['titulo', 'telefono', 'email', 'direccion', 'horarios', 'activo']
    
    def has_add_permission(self, request):
        return not Contacto.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True

@admin.register(Informacion)
class InformacionAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    ordering = ['orden']

@admin.register(Suscripcion)
class SuscripcionAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'activo']
    fields = ['titulo', 'descripcion', 'activo']
    
    def has_add_permission(self, request):
        return not Suscripcion.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True

@admin.register(RedSocial)
class RedSocialAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'icono', 'url', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    ordering = ['orden']
    
    class Media:
        css = {
            'all': ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css',)
        }

@admin.register(SeccionCategoria)
class SeccionCategoriaAdmin(admin.ModelAdmin):
    list_display = ['categoria', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    list_filter = ['activo']
    ordering = ['orden']

class DetallePedidoInline(admin.TabularInline):
    model = DetallePedido
    extra = 1
    fields = ['producto', 'nombre_manual', 'cantidad', 'precio', 'personalizacion', 'ver_imagenes']
    readonly_fields = ['ver_imagenes']

    def ver_imagenes(self, obj):
        if not obj.pk:
            return '-'
        imgs = obj.imagenes_personalizacion.all()
        if not imgs:
            if obj.imagen_personalizacion:
                return format_html(
                    '<a href="{}" target="_blank" style="display:inline-block;margin:2px;">'
                    '<img src="{}" style="height:100px;border-radius:6px;border:1px solid #ddd;">'
                    '<br><small>Descargar</small></a>',
                    obj.imagen_personalizacion.url, obj.imagen_personalizacion.url
                )
            return '-'
        html = ''
        for i, img in enumerate(imgs):
            html += (
                f'<a href="{img.imagen.url}" target="_blank" download '
                f'style="display:inline-block;margin:4px;text-align:center;text-decoration:none;">'
                f'<img src="{img.imagen.url}" style="height:120px;width:120px;object-fit:cover;'
                f'border-radius:8px;border:2px solid #ddd;display:block;">'
                f'<small style="color:#666;">Foto {i+1} ⬇</small></a>'
            )
        return format_html('<div style="display:flex;flex-wrap:wrap;gap:4px;">{}</div>', mark_safe(html))
    ver_imagenes.short_description = 'Fotos del cliente'

@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ['id', 'nombre_completo', 'email_cliente', 'telefono_cliente', 'total', 'estado', 'fecha', 'boton_link_pago']
    list_filter = ['estado', 'fecha']
    search_fields = ['id', 'usuario__username', 'email_cliente', 'nombre_cliente', 'apellido_cliente', 'rut_cliente']
    readonly_fields = ['fecha', 'boton_link_pago']
    inlines = [DetallePedidoInline]
    fieldsets = (
        ('Estado del Pedido', {
            'fields': ('estado', 'total', 'fecha', 'boton_link_pago')
        }),
        ('Datos del Cliente', {
            'fields': ('usuario', 'nombre_cliente', 'apellido_cliente', 'rut_cliente', 'email_cliente', 'telefono_cliente')
        }),
        ('Envío', {
            'fields': ('tipo_envio', 'region_envio', 'ciudad_envio', 'direccion_envio')
        }),
        ('Notas', {
            'fields': ('notas',)
        }),
    )

    def nombre_completo(self, obj):
        nombre = f'{obj.nombre_cliente} {obj.apellido_cliente}'.strip()
        return nombre or (obj.usuario.username if obj.usuario else 'Invitado')
    nombre_completo.short_description = 'Cliente'

    def boton_link_pago(self, obj):
        if not obj.pk:
            return '-'
        return format_html(
            '<a href="/generar-link-pago/{}/" target="_blank" '
            'style="background:#28a745;color:#fff;padding:6px 14px;border-radius:6px;'
            'text-decoration:none;font-weight:bold;font-size:13px;">'
            '🔗 Generar link de pago</a>',
            obj.pk
        )
    boton_link_pago.short_description = 'Link de pago'

@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = ['id', 'pedido', 'metodo', 'estado', 'monto', 'fecha_creacion']
    list_filter = ['metodo', 'estado', 'fecha_creacion']
    search_fields = ['pedido__id', 'token_pago', 'id_transaccion']
    readonly_fields = ['fecha_creacion', 'fecha_pago', 'datos_respuesta']

@admin.register(ProyectoPortafolio)
class ProyectoPortafolioAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'categoria', 'tecnologias', 'orden', 'activo']
    list_editable = ['orden', 'activo']
    list_filter = ['categoria', 'activo']
    search_fields = ['titulo', 'descripcion']
    ordering = ['orden']
    fieldsets = (
        ('Información del Proyecto', {
            'fields': ('titulo', 'descripcion', 'categoria', 'tecnologias')
        }),
        ('Imagen y Link', {
            'fields': ('imagen', 'url_proyecto'),
        }),
        ('Configuración', {
            'fields': ('orden', 'activo'),
        }),
    )


@admin.register(Descuento)
class DescuentoAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'codigo', 'tipo', 'valor', 'aplica_a', 'activo', 'usos_actuales', 'fecha_fin']
    list_editable = ['activo']
    list_filter = ['tipo', 'aplica_a', 'activo']
    search_fields = ['nombre', 'codigo']
    filter_horizontal = ['productos', 'categorias']
    fieldsets = (
        ('Información del descuento', {
            'fields': ('nombre', 'codigo', 'tipo', 'valor', 'activo')
        }),
        ('¿A quién aplica?', {
            'fields': ('aplica_a', 'productos', 'categorias'),
            'description': 'Si aplica a “todos”, deja productos y categorías vacíos.'
        }),
        ('Vigencia y límites', {
            'fields': ('fecha_inicio', 'fecha_fin', 'usos_maximos', 'usos_actuales'),
        }),
    )
    readonly_fields = ['usos_actuales']


@admin.register(Resena)
class ResenaAdmin(admin.ModelAdmin):
    list_display = ['producto', 'nombre', 'puntuacion', 'aprobada', 'fecha']
    list_filter = ['aprobada', 'puntuacion']
    list_editable = ['aprobada']
    search_fields = ['nombre', 'comentario', 'producto__nombre']
    actions = ['aprobar_resenas']

    def aprobar_resenas(self, request, queryset):
        queryset.update(aprobada=True)
        self.message_user(request, f'{queryset.count()} reseña(s) aprobada(s).')
    aprobar_resenas.short_description = '✅ Aprobar reseñas seleccionadas'


@admin.register(AgendaMes)
class AgendaMesAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'badge', 'imagen_posicion', 'activo']
    list_editable = ['activo']
    fieldsets = (
        ('Producto', {
            'fields': ('producto', 'badge', 'subtitulo', 'activo')
        }),
        ('Fondo del banner', {
            'fields': ('color_fondo', 'banner_imagen'),
            'description': 'Si subes imagen de fondo, el color se ignora.'
        }),
        ('Colores y textos', {
            'fields': ('color_texto', 'texto_btn_ver', 'texto_btn_carrito'),
        }),
        ('Imagen del producto', {
            'fields': ('imagen_posicion', 'imagen_padding'),
            'description': 'Controla dónde aparece la imagen y cuánto espacio tiene alrededor.'
        }),
    )

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in ('color_fondo', 'color_texto'):
            kwargs['widget'] = ColorPickerWidget()
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def has_add_permission(self, request):
        return not AgendaMes.objects.exists()


@admin.register(InstagramConfig)
class InstagramConfigAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'titulo', 'mostrar_en_home', 'activo']
    list_editable = ['mostrar_en_home', 'activo']
    
    def has_add_permission(self, request):
        return not InstagramConfig.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return True