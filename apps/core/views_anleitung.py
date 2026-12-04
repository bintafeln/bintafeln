"""Betriebsanleitung und Übergabe-Notizen (ADR 0213)."""

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import anleitung, papierkorb
from apps.core.models import UebergabeNotiz
from apps.core.pdf import pdf_antwort
from apps.konten import rollen

lesen = rollen.recht_erforderlich("system.anleitung")
pflegen = rollen.recht_erforderlich("system.uebergabe")


class NotizForm(forms.ModelForm):
    text = forms.CharField(
        label="Text", required=False, widget=forms.Textarea(attrs={"rows": 8}),
        help_text="Keine Passwörter, PINs oder Schlüssel eintragen – nur, wo sie liegen und wer "
        "sie hat. Adressen von Servern, Namen von Anbietern und Ansprechpersonen gehören hierher.",
    )  # fmt: skip

    class Meta:
        model = UebergabeNotiz
        fields = ["titel"]  # Reihenfolge per ↑/↓ in der Liste (ADR 0224)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["text"].initial = self.instance.text
        self.order_fields(["titel", "text"])


@never_cache
@lesen
def uebersicht(request):
    return render(request, "core/anleitung.html", {
        "kapitel": anleitung.kapitel_titel(), "notizen": UebergabeNotiz.objects.all(),
        "teile": anleitung.installation(request),
        "darf_pflegen": rollen.hat_recht(request.user, "system.uebergabe"),
    })  # fmt: skip


@never_cache
@lesen
def als_pdf(request):
    return pdf_antwort(anleitung.pdf(request), "bintafeln-betriebsanleitung.pdf")


@never_cache
@lesen
@pflegen
def notiz(request, pk=None):
    eintrag = get_object_or_404(UebergabeNotiz, pk=pk) if pk else UebergabeNotiz()
    form = NotizForm(request.POST or None, instance=eintrag)
    if request.method == "POST" and form.is_valid():
        eintrag = form.save(commit=False)
        eintrag.text = form.cleaned_data["text"].strip()
        eintrag.geaendert_von = request.user.get_full_name() or request.user.get_username()
        eintrag.save()
        messages.success(request, f"Übergabe-Notiz „{eintrag}“ gespeichert.")
        return redirect("core:anleitung")
    return render(request, "core/anleitung_notiz.html", {"form": form, "notiz": eintrag})


@require_POST
@lesen
@pflegen
def notiz_loeschen(request, pk):
    eintrag = get_object_or_404(UebergabeNotiz, pk=pk)
    papierkorb.loeschen(request.user, "Übergabe-Notiz", eintrag.titel, eintrag,
                        recht="system.uebergabe")  # fmt: skip
    messages.success(request, "Die Übergabe-Notiz liegt im Papierkorb.")
    return redirect("core:anleitung")
