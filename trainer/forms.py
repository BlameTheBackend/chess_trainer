from django import forms
class ImportForm(forms.Form):
    title = forms.CharField(label='Название репертуара',max_length=120,widget=forms.TextInput(attrs={'placeholder':'Например, мой итальянский репертуар'}))
    color = forms.ChoiceField(label='Играю за',choices=[('white','Белых'),('black','Чёрных')])
    file = forms.FileField(label='Файл PGN',required=False,widget=forms.FileInput(attrs={'accept':'.pgn'}))
    pgn = forms.CharField(label='Или вставьте PGN',required=False,widget=forms.Textarea(attrs={'rows':8,'placeholder':'1. e4 e5 2. Nf3 Nc6 3. Bc4 *'}))
    def clean(self):
        data = super().clean()
        upload = data.get('file')
        if upload:
            if upload.size > 10 * 1024 * 1024:
                raise forms.ValidationError('Максимальный размер PGN — 10 МБ.')
            try:
                data['pgn'] = upload.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                raise forms.ValidationError('Сохраните файл в кодировке UTF-8.')
        if not data.get('pgn','').strip():
            raise forms.ValidationError('Загрузите файл или вставьте запись партии.')
        return data
