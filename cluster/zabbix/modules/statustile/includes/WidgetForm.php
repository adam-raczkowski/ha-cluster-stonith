<?php declare(strict_types = 0);

namespace Modules\StatusTile\Includes;

use Zabbix\Widgets\{
	CWidgetField,
	CWidgetForm
};

use Zabbix\Widgets\Fields\{
	CWidgetFieldColor,
	CWidgetFieldIntegerBox,
	CWidgetFieldMultiSelectItem,
	CWidgetFieldTextArea,
	CWidgetFieldTextBox,
	CWidgetFieldThresholds
};

/**
 * Pola kafelka: pozycja, tytuł, podpis, tekst przy braku danych, liczba miejsc po przecinku, kolor domyślny,
 * progi (wartości liczbowe) i wzorce kolorów dla wartości tekstowych („wzorzec KOLOR” w wierszu).
 */
class WidgetForm extends CWidgetForm {

	public function addFields(): self {
		return $this
			->addField(
				(new CWidgetFieldMultiSelectItem('itemid', _('Item')))
					->setFlags(CWidgetField::FLAG_NOT_EMPTY | CWidgetField::FLAG_LABEL_ASTERISK)
					->setMultiple(false)
			)
			->addField(new CWidgetFieldTextBox('title', 'Tytuł'))
			->addField(new CWidgetFieldTextBox('subtitle', 'Podpis'))
			->addField((new CWidgetFieldTextBox('empty_text', 'Tekst przy braku danych'))->setDefault('brak danych'))
			->addField((new CWidgetFieldIntegerBox('decimal_places', _('Decimal places'), 0, 10))->setDefault(0))
			->addField(new CWidgetFieldColor('bg_color', _('Background color')))
			->addField(new CWidgetFieldThresholds('thresholds', _('Thresholds')))
			->addField(new CWidgetFieldTextArea('highlights', 'Wzorce tekstu (wyrażenie KOLOR)'));
	}
}
