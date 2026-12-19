import { Activity, HelpCircle, History, Home, Map, MapPin, ShieldPlus, SlidersHorizontal, Users } from 'lucide-react';

export const navigation = [
  { label: 'Home', href: '/', icon: Home },
  { label: 'Plan Journey', href: '/plan', icon: MapPin },
  { label: 'Journey Setup', href: '/setup', icon: SlidersHorizontal },
  { label: 'Active Journey', href: '/active', icon: Activity },
  { label: 'Station map', href: '/stations', icon: Map },
  { label: 'Rescue & Plan B', href: '/rescue', icon: ShieldPlus },
  { label: 'My Journeys', href: '/journeys', icon: History },
  { label: 'Shared Journey', href: '/shared', icon: Users },
  { label: 'Help', href: '/help', icon: HelpCircle },
];