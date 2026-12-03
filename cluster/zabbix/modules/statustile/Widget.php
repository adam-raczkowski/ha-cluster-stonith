<?php declare(strict_types = 0);

namespace Modules\StatusTile;

use Zabbix\Core\CWidget;

class Widget extends CWidget {

	public function getDefaultName(): string {
		return _('Kafelek stanu');
	}
}
