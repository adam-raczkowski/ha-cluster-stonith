<?php declare(strict_types = 0);

/**
 * @var CView $this
 * @var array $data
 */

(new CWidgetFormView($data))
	->addField(new CWidgetFieldMultiSelectItemView($data['fields']['itemid']))
	->addField(new CWidgetFieldTextBoxView($data['fields']['title']))
	->addField(new CWidgetFieldTextBoxView($data['fields']['subtitle']))
	->addField(new CWidgetFieldTextBoxView($data['fields']['empty_text']))
	->addField(new CWidgetFieldIntegerBoxView($data['fields']['decimal_places']))
	->addField(new CWidgetFieldColorView($data['fields']['bg_color']))
	->addField(new CWidgetFieldThresholdsView($data['fields']['thresholds']))
	// wzorce kolorów dla wartości tekstowych: w każdym wierszu „wyrażenie_regularne KOLOR”,
	// np. „^Primary$ 2E7D32”
	->addField(new CWidgetFieldTextAreaView($data['fields']['highlights']))
	->show();
