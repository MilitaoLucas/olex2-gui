from __future__ import division
from cctbx_olex_adapter import OlexCctbxAdapter

from olexFunctions import OV
from variableFunctions import nsa2_get_param
import olx

from cctbx import statistics
from cctbx.array_family import flex
from cctbx import uctbx

import iotbx
from iotbx.merging_statistics import *

import math

class empty: pass
def ShowFitSummary(f):
  print("is_well_defined:", f.is_well_defined())
  print("y_intercept: %.4f" %f.y_intercept())
  print("slope: %.4f" %f.slope())


class OlexCctbxGraphs(OlexCctbxAdapter):
  def __init__(self, graph, *args, **kwds):
    OlexCctbxAdapter.__init__(self)
    if self.reflections is None:
      raise RuntimeError("There was an error reading the reflection file.")
    self.graph = graph
    # twinning=self.olx_atoms.model.get('twin')

    bitmap = 'working'
    OV.CreateBitmap(bitmap)

    try:
      if graph == "wilson":
        self.xy_plot = wilson_statistics(self.xray_structure(), self, **kwds)

      elif graph == "completeness":
        self.xy_plot = completeness_statistics(self.reflections, self.wavelength, **kwds)

      elif graph == "cumulative":
        self.xy_plot = cumulative_intensity_distribution(self, **kwds)

      elif graph == "sys_absent":
        self.xy_plot = sys_absent_intensity_distribution(self.reflections)

    except Exception as err:
      raise Exception(err)
    finally:
      OV.DeleteBitmap(bitmap)

class OlexCctbxReflectionStats(OlexCctbxAdapter):
  def __init__(self, *args, **kwds):
    OlexCctbxAdapter.__init__(self)
    if self.reflections is None:
      raise RuntimeError("There was an error reading the reflection file.")
    #twinning=self.olx_atoms.model.get('twin')
    try:
      import iotbx.command_line.reflection_statistics
      import sys
      saveout = sys.stdout
      from cStringIO import StringIO
      s = StringIO()
      sys.stdout = s
      self.cctbx_stats = iotbx.command_line.reflection_statistics.array_cache(self.reflections.f_obs, 10, 3)
      #self.cctbx_stats.show_completeness()
      sys.stdout = saveout

      wFile = open(OV.StrDir() + '/reflection-stats-summary.htm','w')
      s.seek(0)
      lines = s.readlines()
      for line in lines:
        wFile.write(line + "<br>")
      wFile.close()

      bitmap = 'working'
      OV.CreateBitmap(bitmap)

#      if stat == "completeness":
#        self.cctbx_stats = completeness_statistics_value(self.reflections, self.wavelength, **kwds)

    except Exception as err:
      raise Exception(err)
    finally:
      OV.DeleteBitmap(bitmap)

class item_vs_resolution(OlexCctbxAdapter):

  def __init__(self, item="r1_factor_vs_resolution", n_bins=10, resolution_as="two_theta"):
    OlexCctbxAdapter.__init__(self)
    self.resolution_as = resolution_as
    self.item = item

    if self.item == "refln_vs_resolution":
      fo2 = self.reflections.f_sq_obs_merged
      fo2.setup_binner(n_bins=n_bins)
      self.info = fo2.info()
      fo2.setup_binner(n_bins=n_bins)
      self.binned_data = fo2.mean(use_binning=True)

    elif self.item == "rmerge_vs_resolution":
      if self.hklf_code == 2:
        fo2, junk = self.get_fo_sq_fc(filtered=False, merge=False)
      else:
        fo2 = self.reflections.f_sq_obs
      self.info = fo2.info()
      try:
        stats = iotbx.merging_statistics.dataset_statistics(fo2, n_bins=n_bins)
      except Exception as err:
        print("Failed to get merging statistics! Maybe the data is already merged?")
        raise(err)
      fo2.setup_binner(n_bins=n_bins)
      self.binned_data = empty()
      self.binned_data.data = [x.r_merge for x in stats.bins]
      self.binned_data.data.append('0')
      self.binned_data.data.insert(0,'0')
      self.binned_data.binner = fo2.binner()
      self.binned_data.show = stats.show
      #for b in result.bins:
        #print b.d_min, b.d_max, b.cc_one_half, b.r_merge

    elif self.item == "i_over_sigma_vs_resolution":
      if self.hklf_code == 2:
        fo2, junk = self.get_fo_sq_fc(filtered=False, merge=True)
      else:
        fo2 = self.reflections.f_sq_obs_merged
      fo2.setup_binner(n_bins=n_bins)
      self.info = fo2.info()
      a = fo2.data()/fo2.sigmas()
      fo2 = fo2.customized_copy(data=a)
      fo2.setup_binner(n_bins=n_bins)
      self.binned_data = fo2.mean(use_binning=True)
      print("CC 1/2 = %.3f" %fo2.cc_one_half())

    elif self.item == "cc_half_vs_resolution":
      fo2 = self.reflections.f_sq_obs
      fo2.setup_binner(n_bins=n_bins)
      self.info = fo2.info()
      a = fo2.data()/fo2.sigmas()
      fo2 = fo2.customized_copy(data=a)
      fo2.setup_binner(n_bins=n_bins)
      self.binned_data = fo2.cc_one_half(use_binning=True)
    elif self.item == "r1_factor_vs_resolution":
      NoSpherA2 = OV.IsNoSpherA2()
      fo2 = None
      fc = None
      if NoSpherA2:
        table_name = str(nsa2_get_param("file"))
        table_name = table_name.lstrip().rstrip()
        fo2, fc = self.get_fo_sq_fc(
          one_h_function=self.get_one_h_function(table_name))
      else:
        fo2, fc = self.get_fo_sq_fc()
      if OV.GetParam("snum.refinement.use_solvent_mask"):
        unused, fc = self.mask_load_and_match(fo2, fc)
      scale_factor = OV.GetOSF()
      fo = fo2.f_sq_as_f()
      fo.setup_binner(n_bins=n_bins)
      self.info = fo.info()
      self.binned_data = fo.r1_factor(fc, scale_factor=math.sqrt(scale_factor), use_binning=True)
    try:
      self.binned_data.show()
    except:
      pass
    something = False
    for i in self.binned_data.data:
      if i != None and i != 0.0:
        something = True
    if something == False:
      print("There appears to be no data to display")
      raise Exception("No data to display!")

  def xy_plot_info(self):
    r = empty()
    if hasattr(self,'item'):
      r.title = self.item
    if (self.info is not None):
      r.title += ": " + str(self.info)
    try:
      d_star_sq = self.binned_data.binner.bin_centers(2)
    except:
      print("This seems to be the new kind of binned data.")
      print("While we learn how to plot this, please look at the table above.")
      return None

    if self.resolution_as == "two_theta":
      resolution = uctbx.d_star_sq_as_two_theta(
        d_star_sq, self.wavelength, deg=True)
    elif self.resolution_as == "d_spacing":
      resolution = uctbx.d_star_sq_as_d(d_star_sq)
    elif self.resolution_as == "d_star_sq":
      resolution = d_star_sq
    elif self.resolution_as == "stol":
      resolution = uctbx.d_star_sq_as_stol(d_star_sq)
    elif self.resolution_as == "stol_sq":
      resolution = uctbx.d_star_sq_as_stol_sq(d_star_sq)
    r.x = resolution

    if self.item == "refln_vs_resolution":
      temp = self.binned_data.binner._counts_complete[1:-1]
      for i in range(len(temp)):
        if(i>0):
          temp[i] = temp[i] + temp[i - 1]
      r.y = temp
    else:
      r.y = self.binned_data.data[1:-1]
    r.xLegend = self.resolution_as
    legend_y = "Y-Axis"
    if "r1" in self.item:
      legend_y = "R1"
    elif "i_over_sigma_vs_resolution" in self.item:
      legend_y = "I/sigma"
    elif "cc_half_vs_resolution" in self.item:
      legend_y = "CC 1/2"
    elif "rmerge_vs_resolution" in self.item:
      legend_y = "R_merge /%"
    elif "refln_vs_resolution" in self.item:
      legend_y = "# of refln."
    r.yLegend = legend_y
    return r


# class r1_factor_vs_resolution(OlexCctbxAdapter):
#  def __init__(self, n_bins=10, resolution_as="two_theta"):
#    OlexCctbxAdapter.__init__(self)
#    self.resolution_as = resolution_as
#    NoSpherA2 = OV.IsNoSpherA2()
#    fo2 = None
#    fc = None
#    if NoSpherA2:
#      from refinement import FullMatrixRefine
#      fmr = FullMatrixRefine()
#      table_name = str(nsa2_get_param("file"))
#      nrml_eqns = fmr.run(build_only=True, table_file_name = table_name)
#      fo2, fc = self.get_fo_sq_fc(one_h_function=nrml_eqns.one_h_linearisation)
#    else:
#      fo2, fc = self.get_fo_sq_fc()
#    scale_factor = OV.GetOSF()
#    fo = fo2.f_sq_as_f()
#    fo.setup_binner(n_bins=n_bins)
#    self.info = fo.info()
#    self.binned_data = fo.r1_factor(fc, scale_factor=math.sqrt(scale_factor), use_binning=True)
#    self.binned_data.show()
#
#  def xy_plot_info(self):
#    r = empty()
#    r.title = "R1 factor vs resolution"
#    if (self.info is not None):
#      r.title += ": " + str(self.info)
#    d_star_sq = self.binned_data.binner.bin_centers(2)
#    if self.resolution_as == "two_theta":
#      resolution = uctbx.d_star_sq_as_two_theta(
#        d_star_sq, self.wavelength, deg=True)
#    elif self.resolution_as == "d_spacing":
#      resolution = uctbx.d_star_sq_as_d(d_star_sq)
#    elif self.resolution_as == "d_star_sq":
#      resolution = d_star_sq
#    elif self.resolution_as == "stol":
#      resolution = uctbx.d_star_sq_as_stol(d_star_sq)
#    elif self.resolution_as == "stol_sq":
#      resolution = uctbx.d_star_sq_as_stol_sq(d_star_sq)
#    r.x = resolution
#    r.y = self.binned_data.data[1:-1]
#    r.xLegend = self.resolution_as
#    r.yLegend = "R1 factor"
#    return r


class scale_factor_vs_resolution(OlexCctbxAdapter):
  def __init__(self, n_bins=10, resolution_as="two_theta", normalize=True):
    OlexCctbxAdapter.__init__(self)
    self.resolution_as = resolution_as
    NoSpherA2 = OV.IsNoSpherA2()
    fo2 = None
    fc = None
    if NoSpherA2:
      table_name = str(nsa2_get_param("file"))
      table_name = table_name.lstrip().rstrip()
      fo2, fc = self.get_fo_sq_fc(
        one_h_function=self.get_one_h_function(table_name))
    else:
      fo2, fc = self.get_fo_sq_fc()
    fo2.setup_binner(n_bins=n_bins)
    self.info = fo2.info()
    if OV.GetParam("snum.refinement.use_solvent_mask"):
      from smtbx import masks
      unused, fc = self.mask_load_and_match(fo2, fc)
    weights = self.compute_weights(fo2, fc)
    self.binned_data = fo2.scale_factor(
      fc, weights=weights, use_binning=True)
    if normalize:
      k = fo2.scale_factor(fc, weights=weights)
      for i_bin in self.binned_data.binner.range_used():
        self.binned_data.data[i_bin] /= k
    self.binned_data.show()

  def xy_plot_info(self):
    r = empty()
    r.title = "Scale factor vs resolution"
    if (self.info is not None):
      r.title += ": " + str(self.info)
    d_star_sq = self.binned_data.binner.bin_centers(2)
    if self.resolution_as == "two_theta":
      resolution = uctbx.d_star_sq_as_two_theta(
        d_star_sq, self.wavelength, deg=True)
    elif self.resolution_as == "d_spacing":
      resolution = uctbx.d_star_sq_as_d(d_star_sq)
    elif self.resolution_as == "d_star_sq":
      resolution = d_star_sq
    elif self.resolution_as == "stol":
      resolution = uctbx.d_star_sq_as_stol(d_star_sq)
    elif self.resolution_as == "stol_sq":
      resolution = uctbx.d_star_sq_as_stol_sq(d_star_sq)
    r.x = resolution
    r.y = self.binned_data.data[1:-1]
    r.xLegend = self.resolution_as
    r.yLegend = "Scale factor"
    return r


def _mask_omitted(adapter, f_mask, obs_omitted, f_calc_omitted):
  """(obs_omitted, f_calc_omitted + mask) for the omitted reflections of a plot, both
  in the order of obs_omitted. f_mask is the whole mask, not the part mask_match
  kept for the included reflections (that part has none of the omitted ones). Only
  reflections the mask really lacks are left out, and then it says how many."""
  if f_calc_omitted is None or obs_omitted is None or obs_omitted.size() == 0:
    return obs_omitted, f_calc_omitted
  f_mask_omit = adapter.mask_match(f_mask, obs_omitted, None)[0]
  if f_mask_omit.size() < obs_omitted.size():
    print("Plot: %d of %d omitted reflections have no solvent mask value and are left out."
          % (obs_omitted.size() - f_mask_omit.size(), obs_omitted.size()))
    obs_omitted = obs_omitted.common_set(f_mask_omit)
  f_calc_omitted = f_calc_omitted.common_set(obs_omitted)
  f_mask_omit = f_mask_omit.common_set(obs_omitted)
  if f_calc_omitted.size() != obs_omitted.size():   # F_calc missing for some: keep the pairs that have both
    obs_omitted = obs_omitted.common_set(f_calc_omitted)
    f_mask_omit = f_mask_omit.common_set(obs_omitted)
  return obs_omitted, f_calc_omitted.array(data=f_calc_omitted.data() + f_mask_omit.data())


class f_obs_vs_f_calc(OlexCctbxAdapter):
  def __init__(self, batch_number=None):
    import os
    from cctbx.array_family import flex
    from cctbx import maptbx, miller, sgtbx, uctbx, xray
    OlexCctbxAdapter.__init__(self)
    NoSpherA2 = OV.IsNoSpherA2()
    batch_numbers = None
    one_h_function = None
    if NoSpherA2:
      table_name = str(nsa2_get_param("file")).lstrip().rstrip()
      one_h_function = self.get_one_h_function(table_name)

    if self.hklf_code == 2:
      if [batch_number, self.reflections.batch_numbers_array].count(None) == 0:
        fo2, f_calc, batch_numbers = self.get_fo_sq_fc(
          one_h_function=one_h_function,
          filtered=True,
          merge=False,
          return_scale_indices=True)
        assert batch_number <= flex.max(batch_numbers), "batch_number <= max(batch_numbers)"
        selection = (batch_numbers == batch_number)
        f_sq_obs_filtered = fo2.select(selection)
        f_obs_filtered = f_sq_obs_filtered.f_sq_as_f()
        f_calc_filtered = f_calc.select(selection)
        f_obs_omitted = None
        f_calc_omitted = None
        batch_numbers = flex.int(f_obs_filtered.size(), int(batch_number))
      else:
        f_sq_obs_filtered, f_calc_filtered, batch_numbers = self.get_fo_sq_fc(
          one_h_function=one_h_function,
          filtered=True,
          merge=False,
          return_scale_indices=True)
        f_obs_filtered = f_sq_obs_filtered.f_sq_as_f()
        f_obs_omitted = None
        f_calc_omitted = None
    elif self.hklf_code == 5:
      f_sq_obs_filtered = None
      f_calc_filtered = None
      if one_h_function is not None:
        f_sq_obs, f_calc = OlexCctbxAdapter(do_filter=False).get_fo_sq_fc(
          one_h_function=one_h_function, filtered=False)
      else:
        f_sq_obs, f_calc = OlexCctbxAdapter(do_filter=False).get_fo_sq_fc(filtered=False)
      f_sq_obs_filtered = f_sq_obs.common_set(self.reflections.f_sq_obs_filtered)
      f_obs_filtered = f_sq_obs_filtered.f_sq_as_f()
      f_obs_omitted = f_sq_obs.lone_set(f_obs_filtered).f_sq_as_f()
      f_calc_filtered = f_calc.common_set(self.reflections.f_sq_obs_filtered)
      f_calc_omitted = f_calc.lone_set(f_calc_filtered)
    else:
      if [batch_number, self.reflections.batch_numbers_array].count(None) == 0:
        assert batch_number <= flex.max(self.reflections.batch_numbers_array.data()), "batch_number <= max(batch_numbers)"
        selection = (self.reflections.batch_numbers_array.data() == batch_number)
        f_sq_obs = self.reflections.f_sq_obs.select(selection)
        merging = self.reflections.merge(f_sq_obs)
        f_obs_merged = merging.array().f_sq_as_f()
        f_obs_filtered = merging.array().f_sq_as_f()
      else:
        f_obs_merged = self.reflections.f_sq_obs_merged.f_sq_as_f()
        f_obs_filtered = f_obs_merged.common_set(self.reflections.f_sq_obs_filtered)
      f_calc_merged = None
      f_calc_filtered = None
      if one_h_function is not None:
        try:
          f_calc_merged = self.f_calc(miller_set=f_obs_merged, one_h_function=one_h_function)
          f_calc_filtered = f_calc_merged.common_set(f_obs_filtered)
          f_calc_omitted = f_calc_merged.common_set(f_obs_merged).lone_set(f_calc_filtered)
        except:
          junk, f_calc_temp = self.get_fo_sq_fc(one_h_function=one_h_function)
          f_calc_merged = f_calc_temp.common_set(f_obs_filtered)
          f_calc_filtered = f_calc_merged
          print("WARNING! It was not possible to obtain all values of Fc values\n for the plot, so omitted values are skipped!")
          f_calc_omitted = None
      else:
        f_calc_merged = self.f_calc(miller_set=f_obs_merged)
        f_calc_filtered = f_calc_merged.common_set(f_obs_filtered)
        f_calc_omitted = f_calc_merged.common_set(f_obs_merged).lone_set(f_calc_filtered)
      f_obs_omitted = f_obs_merged.lone_set(f_obs_filtered)
      f_sq_obs_filtered = self.reflections.f_sq_obs_filtered
    k = math.sqrt(OV.GetOSF())
    if OV.GetParam("snum.refinement.use_solvent_mask"):
      f_mask = self.load_mask()
      if f_mask:
        # mask_match cuts the mask down to the included reflections: the omitted ones
        # are matched against the whole mask
        f_mask_all = f_mask
        f_mask, f_calc_filtered = self.mask_match(f_mask_all, f_obs_filtered, f_calc_filtered)
        f_obs_filtered = f_sq_obs_filtered.f_sq_as_f()
        f_obs_omitted, f_calc_omitted = _mask_omitted(self, f_mask_all, f_obs_omitted, f_calc_omitted)
    fo = flex.abs(f_obs_filtered.data())
    fc = flex.abs(f_calc_filtered.data())
    fo /= k
    fit = flex.linear_regression(fc, fo)
    #ShowFitSummary(fit)
    plot = empty()
    plot.indices = f_obs_filtered.indices()
    plot.f_obs = fo
    plot.f_calc = fc
    if f_calc_omitted:
      plot.f_calc_omitted = flex.abs(f_calc_omitted.data())
      if f_obs_omitted:
        plot.f_obs_omitted = flex.abs(f_obs_omitted.data()) / k
        plot.indices_omitted = f_obs_omitted.indices()
      else:
        plot.f_obs_omitted = None
        plot.indices_omitted = None
    else:
      plot.f_calc_omitted = None
      plot.f_obs_omitted = None
      plot.indices_omitted = None
    plot.fit_slope = fit.slope()
    plot.fit_y_intercept = fit.y_intercept()
    plot.xLegend = "F calc"
    plot.yLegend = "F obs"
    plot.omit = self.reflections._omit
    plot.omit_shel = self.reflections._shel
    plot.batch_numbers = batch_numbers
    plot.hklf_code = self.hklf_code
    self.xy_plot = plot

class I_obs_vs_I_calc(OlexCctbxAdapter):
  def __init__(self, batch_number=None):
    import os
    from cctbx.array_family import flex
    from cctbx import maptbx, miller, sgtbx, uctbx, xray
    OlexCctbxAdapter.__init__(self)
    NoSpherA2 = OV.IsNoSpherA2()
    batch_numbers = None
    do_scale = True
    one_h_function = None
    f_calc, f_calc_omitted = None, None
    I_obs_omitted, I_calc_omitted = None, None
    if NoSpherA2:
      table_name = str(nsa2_get_param("file")).lstrip().rstrip()
      one_h_function = self.get_one_h_function(table_name)

    if self.hklf_code == 2:
      if [batch_number, self.reflections.batch_numbers_array].count(None) == 0:
        I_obs, f_calc, batch_numbers = self.get_fo_sq_fc(
          one_h_function=one_h_function,
          filtered=True,
          merge=False,
          return_scale_indices=True)
        assert batch_number <= flex.max(batch_numbers), "batch_number <= max(batch_numbers)"
        selection = (batch_numbers == batch_number)
        I_obs_filtered = I_obs.select(selection)
        f_calc = f_calc.select(selection)
        batch_numbers = flex.int(I_obs_filtered.size(), int(batch_number))
      else:
        I_obs_filtered, f_calc, batch_numbers = self.get_fo_sq_fc(
          one_h_function=one_h_function,
          filtered=True,
          merge=False,
          return_scale_indices=True)
    elif self.hklf_code == 5:
      if one_h_function is not None:
        I_obs, f_calc = self.get_fo_sq_fc(
          one_h_function=one_h_function,
          filtered=False)
      else:
        I_obs, f_calc = self.get_fo_sq_fc(filtered=False)
      I_obs_filtered = I_obs.common_set(self.reflections.f_sq_obs_filtered)
      I_obs_omitted = I_obs.lone_set(I_obs_filtered)
      f_calc_ = f_calc.common_set(self.reflections.f_sq_obs_filtered)
      f_calc_omitted, f_calc = f_calc.lone_set(f_calc_), f_calc_
    else:
      if [batch_number, self.reflections.batch_numbers_array].count(None) == 0:
        assert batch_number <= flex.max(self.reflections.batch_numbers_array.data()), "batch_number <= max(batch_numbers)"
        selection = (self.reflections.batch_numbers_array.data() == batch_number)
        f_sq_obs = self.reflections.f_sq_obs.select(selection)
        merging = self.reflections.merge(f_sq_obs)
        I_obs_merged = merging.array()
        I_obs_filtered = merging.array()
      else:
        I_obs_merged = self.reflections.f_sq_obs_merged
        I_obs_filtered = I_obs_merged.common_set(self.reflections.f_sq_obs_filtered)
      if OV.IsEDRefinement():
        I_obs_all, I_calc_all = OV.GetACI().EDI.compute_Io_Ic(merge=False, skip_omitted=False)
        I_obs_filtered, I_calc_filtered = OV.GetACI().EDI.compute_Io_Ic(merge=False, skip_omitted=True)
        I_obs_omitted = I_obs_all.lone_set(I_obs_filtered)
        I_calc_omitted = I_calc_all.lone_set(I_calc_filtered)
        do_scale = False
      else:
        if one_h_function is not None:
          try:
            f_calc = self.f_calc(miller_set=I_obs_merged, one_h_function=one_h_function)
            I_calc_filtered = I_calc_filtered.common_set(I_obs_filtered)
            f_calc = f_calc.common_set(I_obs_filtered)
            f_calc_omitted = f_calc.lone_set(I_calc_filtered)
          except:
            junk, f_calc = self.get_fo_sq_fc(one_h_function=one_h_function)
            f_calc = f_calc.common_set(I_obs_filtered)
            print("WARNING! It was not possible to obtain all values of Ic values\n for the plot, so omitted values are skipped!")
            I_calc_omitted = None
        else:
          f_calc = self.f_calc(miller_set=I_obs_merged)
          f_calc_ = f_calc.common_set(I_obs_filtered)
          f_calc_omitted, f_calc = f_calc.common_set(I_obs_merged).lone_set(f_calc_), f_calc_
        I_obs_omitted = I_obs_merged.lone_set(I_obs_filtered)
        I_obs_filtered = self.reflections.f_sq_obs_filtered

    if f_calc:
      if OV.GetParam("snum.refinement.use_solvent_mask"):
        f_mask = self.load_mask()
        if f_mask:
          f_mask_all = f_mask   # the omitted reflections against the whole mask, as in f_obs_vs_f_calc
          f_mask, f_calc = self.mask_match(f_mask_all, I_obs_filtered, f_calc)
          I_obs_omitted, f_calc_omitted = _mask_omitted(self, f_mask_all, I_obs_omitted, f_calc_omitted)
      I_calc_filtered = f_calc.as_amplitude_array().f_as_f_sq()
      if f_calc_omitted != None and I_obs_omitted.size() > 0:
        I_calc_omitted = f_calc_omitted.as_amplitude_array().f_as_f_sq()

    Io = flex.abs(I_obs_filtered.data())
    Ic = flex.abs(I_calc_filtered.data())
    if do_scale:
      k = OV.GetOSF()
      Io /= k
    # fit = flex.linear_regression(fc, fo)
    # ShowFitSummary(fit)

    plot = empty()
    plot.indices = I_obs_filtered.indices()
    plot.I_obs = Io
    plot.I_calc = Ic
    if I_calc_omitted:
      plot.I_calc_omitted = flex.abs(I_calc_omitted.data())
      if I_obs_omitted:
        if do_scale:
          plot.I_obs_omitted = flex.abs(I_obs_omitted.data()) / k
        else:
          plot.I_obs_omitted = I_obs_omitted.data()
        plot.indices_omitted = I_obs_omitted.indices()
      else:
        plot.I_obs_omitted = None
        plot.indices_omitted = None
    else:
      plot.I_calc_omitted = None
      plot.I_obs_omitted = None
      plot.indices_omitted = None
    #plot.fit_slope = fit.slope()
    #plot.fit_y_intercept = fit.y_intercept()
    plot.xLegend = "I calc"
    plot.yLegend = "I obs"
    plot.omit = self.reflections._omit
    plot.omit_shel = self.reflections._shel
    plot.batch_numbers = batch_numbers
    plot.hklf_code = self.hklf_code
    self.xy_plot = plot

class f_obs_over_f_calc(OlexCctbxAdapter):
  def __init__(self,
               binning=False,
               n_bins=None,
               resolution_as="two_theta"):
    OlexCctbxAdapter.__init__(self)

    NoSpherA2 = OV.IsNoSpherA2()
    f_sq_obs_filtered = None
    f_calc_filtered = None
    if NoSpherA2:
      table_name = str(nsa2_get_param("file"))
      f_sq_obs_filtered, f_calc_filtered = self.get_fo_sq_fc(
        one_h_function=self.get_one_h_function(table_name))
    else:
      f_sq_obs_filtered, f_calc_filtered = self.get_fo_sq_fc()
    f_obs_filtered = f_sq_obs_filtered.f_sq_as_f()
    if OV.GetParam("snum.refinement.use_solvent_mask"):
      unused, f_calc_filtered = self.mask_load_and_match(f_sq_obs_filtered, f_calc_filtered)
    k = math.sqrt(OV.GetOSF())
    if binning == True:
      assert n_bins is not None
      binner = f_obs_filtered.setup_binner(n_bins=n_bins)
      f_calc_filtered = f_calc_filtered.as_amplitude_array()
      f_calc_filtered.use_binning(binner)
      sum_fo = flex.double(f_obs_filtered.sum(use_binning=True).data[1:-1])
      sum_fc = flex.double(f_calc_filtered.sum(use_binning=True).data[1:-1])
      fo_over_fc = sum_fo/(sum_fc*k)
      d_star_sq = binner.bin_centers(2)
    else:
      fc = flex.abs(f_calc_filtered.data())
      fc *= k
      fo = flex.abs(f_obs_filtered.data())
      fo_over_fc = fo/fc
      d_star_sq = f_calc_filtered.d_star_sq().data()
    if resolution_as == "two_theta":
      resolution = uctbx.d_star_sq_as_two_theta(
        d_star_sq, self.wavelength, deg=True)
    elif resolution_as == "d_spacing":
      resolution = uctbx.d_star_sq_as_d(d_star_sq)
    elif resolution_as == "d_star_sq":
      resolution = d_star_sq
    elif resolution_as == "stol":
      resolution = uctbx.d_star_sq_as_stol(d_star_sq)
    elif resolution_as == "stol_sq":
      resolution = uctbx.d_star_sq_as_stol_sq(d_star_sq)
    plot = empty()
    plot.indices = f_obs_filtered.indices()
    plot.f_obs_over_f_calc = fo_over_fc
    plot.resolution = resolution
    plot.xLegend = resolution_as
    if binning == True:
      plot.yLegend = "Sum|Fo| / Sum|Fc|"
    else:
      plot.yLegend = "F obs/F calc"
    self.xy_plot = plot


class normal_probability_plot(OlexCctbxAdapter):
  def __init__(self,
               distribution=None):
    OlexCctbxAdapter.__init__(self)
    from scitbx.math import distributions
    NoSpherA2 = OV.IsNoSpherA2()
    f_sq_obs = None
    f_calc = None
    if NoSpherA2:
      table_name = str(nsa2_get_param("file"))
      f_sq_obs, f_calc = self.get_fo_sq_fc(
        one_h_function=self.get_one_h_function(table_name))
    else:
      f_sq_obs, f_calc = self.get_fo_sq_fc()
    if OV.GetParam("snum.refinement.use_solvent_mask"):
      unused, f_calc = self.mask_load_and_match(f_sq_obs, f_calc)
    f_obs = f_sq_obs.f_sq_as_f()
    f_sq_calc = f_calc.as_intensity_array()
    if distribution is None:
      distribution = distributions.normal_distribution()
    self.info = None
    weights = self.compute_weights(f_sq_obs, f_calc)
    #
    scale_factor = OV.GetOSF()
    observed_deviations = flex.sqrt(weights) * (
      f_sq_obs.data() - scale_factor * f_sq_calc.data())
    selection = flex.sort_permutation(observed_deviations)
    self.x = distribution.quantiles(f_sq_obs.size())
    self.y = observed_deviations.select(selection)
    self.indices = f_sq_obs.indices().select(selection)
    self.amplitudes_array = f_obs.as_amplitude_array()
    fit = flex.linear_regression(self.x[5:-5], self.y[5:-5])
    corr = flex.linear_correlation(self.x[5:-5], self.y[5:-5])
    #ShowFitSummary(fit)
    assert fit.is_well_defined()
    self.fit_y_intercept = fit.y_intercept()
    self.fit_slope = fit.slope()
    self.correlation = corr.coefficient()
    print("coefficient: %.4f" %self.correlation)

  def xy_plot_info(self):
    r = empty()
    r.title = "Normal probability plot"
    if (self.info != 0):
      r.title += ": " + str(self.info)
    r.x = self.x
    r.y = self.y
    r.indices = self.indices
    r.fit_slope = self.fit_slope
    r.fit_y_intercept = self.fit_y_intercept
    r.amplitudes_array = self.amplitudes_array
    r.xLegend = "Expected deviations"
    r.yLegend = "Observed deviations"
    r.R = self.correlation
    return r

class fractal_dimension(OlexCctbxAdapter):
  def __init__(self,
               parent = None,
               resolution=0.1,
               stepsize=0.01):
    import olex, os
    self.info = OV.ModelSrc()
    map_type = "diff"
    stem = "%s_%s" % (self.info, map_type)
    plot = stem + ".cube_fractal_plot"  # NoSpherA2 names it after the map, .cube or .cubeb alike
    if os.path.exists(plot):
      os.remove(plot)  # a plot left by an earlier run would pass as this one's
    olex.m("spy.NoSpherA2.residual_map(%s, False, False, True)"%(str(resolution)))  # binary .cubeb, NoSpherA2 loads it in ms
    print("Made residual density map\nAnalyzing...")
    self._run_fractal(stem + ".cubeb")
    if not os.path.exists(plot):
      # NoSpherA2 older than 21 Sep 2026 cannot read .cubeb and writes no plot; the text .cube works with every version
      print("NoSpherA2 wrote no fractal plot from the .cubeb (older than 21 Sep 2026?), retrying with a text .cube")
      olex.m("spy.NoSpherA2.residual_map(%s, False, False, False)"%(str(resolution)))
      self._run_fractal(stem + ".cube")
    if not os.path.exists(plot):
      raise RuntimeError("NoSpherA2 -fractal wrote no %s, see its output above" % plot)

    with open(plot, 'r') as file:
      lines = file.readlines()
    info = lines[0].split()
    steps = int(info[0])
    e_gross = float(info[3])
    e_net = float(info[4])
    self.e_net = e_net
    self.e_gross = e_gross
    print("Min: " + str(float(info[1])) + " Max: " + str(float(info[2])) + " e_gross: " + str(e_gross) + " e_net: " + str(e_net))
    self.x = flex.double(steps)
    self.y = flex.double(steps)
    for i in range(steps):
      temp = lines[i+1].split()
      self.x[i],self.y[i] = float(temp[0]),float(temp[1])

    print("Done!\nFractal Dimension plot according to K. Meindl and J. Henn (2008), Acta Cryst. A64, 404-418.")

  def _run_fractal(self, map_file):
    import os, subprocess, sys
    # a quick check, so run it in the NoSpherA2 library Olex2 already holds (FLINT's) instead of a 75 MB process;
    # the exe stays the fallback when the library is missing or the call fails
    from cctbx_olex_adapter import _nsa2_dll
    dll = _nsa2_dll()
    if dll is not None:
      import ctypes
      log = os.path.abspath(map_file) + ".log"
      enc = "mbcs" if os.name == "nt" else "utf-8"  # narrow argv is read in the ANSI code page on Windows
      argv = [x.encode(enc) for x in ["NoSpherA2", "-out", log, "-fractal", os.path.abspath(map_file)]]
      with dll.olex_lock:
        rc = dll.nosphera2_run(len(argv), (ctypes.c_char_p*len(argv))(*argv))
      if rc == 0:
        return  # the log is the banner and citations; the result is the plot, read by the caller
      try:
        with open(log, errors="replace") as f:
          tail = [x for x in f.read().splitlines() if x.strip()]
      except OSError:
        tail = []
      print("NoSpherA2 library returned %d (%s); launching NoSpherA2.exe" % (rc, " | ".join(tail[-2:]) or "no output"))
    startinfo = None
    if sys.platform[:3] == 'win':
      startinfo = subprocess.STARTUPINFO()
      startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
      startinfo.wShowWindow = subprocess.SW_HIDE
    with subprocess.Popen([OV.GetVar("NoSpherA2"), "-fractal", map_file], stdout=subprocess.PIPE, startupinfo=startinfo) as p:
      for c in iter(lambda: p.stdout.read(1), b''):
        sys.stdout.write(c.decode())
        sys.stdout.flush()

  def xy_plot_info(self):
    r = empty()
    r.title = "Fractal Dimension Plot"
    if (self.info != 0):
      r.title += ": " + str(self.info)
    r.x = self.x
    r.y = self.y
    r.e_net = self.e_net
    r.e_gross = self.e_gross
    if OV.IsEDData():
      r.xLegend = "phi /eA^(-1)"
      r.yLegend = "df(phi)"
    else:
      r.xLegend = "rho /eA^(-3)"
      r.yLegend = "df(rho)"
    return r

class bijvoet_differences_NPP:
  def __init__(self, hooft_analysis=None, use_students_t=False,
               scale=None, use_fcf=False):
    from smtbx import absolute_structure
    self.have_bijvoet_pairs = False
    if hooft_analysis is None:
      import cctbx_olex_adapter
      if use_students_t:
        hooft_analysis = cctbx_olex_adapter.students_t_hooft_analysis(
          use_fcf=use_fcf)
      else:
        hooft_analysis = cctbx_olex_adapter.hooft_analysis(use_fcf=use_fcf)
      if not hasattr(hooft_analysis, 'delta_fo2'):
        return
      hooft_analysis.show()
    self.have_bijvoet_pairs = True
    self.plot = absolute_structure.bijvoet_differences_probability_plot(
      hooft_analysis, use_students_t_distribution=use_students_t)
    self.plot.show()

  def xy_plot_info(self):
    if not self.have_bijvoet_pairs: return None
    r = empty()
    r.title = "Bijvoet difference normal probability plot"
    r.x = self.plot.x
    r.y = self.plot.y
    r.indices = self.plot.delta_fc2.indices()
    r.fit_slope = self.plot.fit.slope()
    r.fit_y_intercept = self.plot.fit.y_intercept()
    r.xLegend = "Expected deviations"
    r.yLegend = "Observed deviations"
    r.R = self.plot.correlation.coefficient()
    return r


class bijvoet_differences_scatter_plot(OlexCctbxAdapter):
  def __init__(self, hooft_analysis=None, use_students_t=False):
    OlexCctbxAdapter.__init__(self)
    self.info = None
    self.have_bijvoet_pairs = False
    if hooft_analysis is None:
      import cctbx_olex_adapter
      if use_students_t:
        hooft_analysis = cctbx_olex_adapter.students_t_hooft_analysis()
      else:
        hooft_analysis = cctbx_olex_adapter.hooft_analysis()
      if not hasattr(hooft_analysis, 'delta_fo2'):
        return
      hooft_analysis.show()
    self.have_bijvoet_pairs = True
    cutoff_factor = 0.12
    selection = (flex.abs(hooft_analysis.delta_fo2.data()) > cutoff_factor
                 * hooft_analysis.delta_fo2.sigmas())
    self.delta_fo2 = hooft_analysis.delta_fo2.select(selection)
    self.delta_fc2 = hooft_analysis.delta_fc2.select(selection)
    self.delta_fo2, minus_fo2 =\
        self.delta_fo2.generate_bijvoet_mates().hemispheres_acentrics()
    self.delta_fc2, minus_fc2 =\
        self.delta_fc2.generate_bijvoet_mates().hemispheres_acentrics()
    # we want to plot both hemispheres
    self.delta_fo2.indices().extend(minus_fo2.indices())
    self.delta_fo2.data().extend(minus_fo2.data() * -1)
    self.delta_fo2.sigmas().extend(minus_fo2.sigmas())
    self.delta_fc2.indices().extend(minus_fc2.indices())
    self.delta_fc2.data().extend(minus_fc2.data() * -1)
    self.indices = self.delta_fo2.indices()

  def xy_plot_info(self):
    if not self.have_bijvoet_pairs: return None
    r = empty()
    r.title = "Bijvoet differences scatter plot"
    try:
      if self.info:
        r.title += ": " + str(self.info)
    except:
      pass
    r.x = self.delta_fc2.data()
    r.y = self.delta_fo2.data()
    fit = flex.linear_regression(r.x, r.y)
    r.fit_slope = fit.slope()
    r.fit_y_intercept = fit.y_intercept()
    r.indices = self.indices
    r.xLegend = "delta Fc2"
    r.yLegend = "delta Fo2"
    r.sigmas = self.delta_fo2.sigmas()
    correlation = flex.linear_correlation(r.x, r.y)
    r.R = correlation.coefficient()
    return r

def wilson_statistics(model, cctbx_adaptor, n_bins=10):
  from cctbx import sgtbx

  p1_space_group = sgtbx.space_group_info(symbol="P 1").group()
  reflections_per_bin=200
  verbose=False

  asu_contents = {}

  for scatterer in model.scatterers():
    if scatterer.scattering_type in list(asu_contents.keys()):
      asu_contents[scatterer.scattering_type] += 1
    else:
      asu_contents.setdefault(scatterer.scattering_type, 1)

  if not asu_contents:
    asu_volume = model.unit_cell().volume()/float(model.space_group().order_z())
    number_carbons = asu_volume/18.0
    asu_contents.setdefault('C', number_carbons)

  if cctbx_adaptor.hklf_code == 5:
    f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_filtered.select(
      cctbx_adaptor.reflections.batch_numbers > 0)
  else:
    f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_filtered

  merging = f_sq_obs.merge_equivalents()
  merging.show_summary()
  f_sq_obs = f_sq_obs.average_bijvoet_mates()
  f_obs = f_sq_obs.f_sq_as_f()
  f_obs.setup_binner(
    #d_min=f_obs.d_min(),
    #d_max=f_obs.d_max_min()[0],
    #auto_binning=True,
    #reflections_per_bin=reflections_per_bin,
    n_bins=n_bins)
  if (0 or verbose):
    f_obs.binner().show_summary()
  wp = statistics.wilson_plot(f_obs, asu_contents, e_statistics=True)
  if (0 or verbose):
    print("wilson_k, wilson_b:", 1/wp.wilson_intensity_scale_factor, wp.wilson_b)
  return wp

class completeness_statistics_value(object):
  def __init__(self, reflections, wavelength=None, verbose=False):
    f_obs=reflections.f_obs
    f_sq_obs = reflections.f_sq_obs_merged
    f_sq_obs = f_sq_obs.eliminate_sys_absent().average_bijvoet_mates()
    f_obs = f_sq_obs.f_sq_as_f()
    #missing_set = f_obs.complete_set().lone_set(f_obs).sort()
    self.completeness_value = f_obs.completeness(use_binning=False)

class completeness_statistics(object):
  def __init__(self, reflections, wavelength=None, reflections_per_bin=20,
               bin_range_as="two_theta", verbose=False, non_anomalous=False):
    assert bin_range_as in ["d_spacing", "d_star_sq", "two_theta", "stol", "stol_sq"]
    f_sq_obs = reflections.f_sq_obs_filtered
    f_obs = f_sq_obs.f_sq_as_f()
    binner = f_obs.complete_set().setup_binner(
      reflections_per_bin=reflections_per_bin,
      auto_binning=True)
    f_obs.use_binning(binner)
    if (0 or verbose):
      f_obs.binner().show_summary()
    missing_set = f_obs.complete_set().lone_set(f_obs).sort()
    self.info = f_obs.info()
    self.completeness = f_obs.completeness(use_binning=True, as_non_anomalous_array=non_anomalous)
    binner = self.completeness.binner
    data = self.completeness.data
    self.x = binner.bin_centers(2)
    self.y = data[1:-1]
    #
    if bin_range_as == "two_theta":
      assert wavelength is not None
      self.x = uctbx.d_star_sq_as_two_theta(self.x, wavelength,deg=True)
      #resolutions = missing_set.two_theta(wavelength=wavelength, deg=True).data()
    elif bin_range_as == "d_spacing":
      self.x = uctbx.d_star_sq_as_d(self.x)
      #resolutions = missing_set.d_spacings().data()
    #elif bin_range_as == "d_star_sq":
      #resolutions = missing_set.d_star_sq().data()
    elif bin_range_as == "stol":
      self.x = uctbx.d_star_sq_as_stol(self.x)
      #resolutions = flex.sqrt(missing_set.sin_theta_over_lambda_sq().data())
    elif bin_range_as == "stol_sq":
      self.x = uctbx.d_star_sq_as_stol_sq(self.x)
      #resolutions = missing_set.sin_theta_over_lambda_sq().data()
    self.missing_set = missing_set
    if missing_set.size() > 0:
      print("Missing data: %s" %missing_set.size())
    else:
      print("No missing data")

def cumulative_intensity_distribution(cctbx_adaptor,
                                      n_bins=20,
                                      verbose=False):
  if cctbx_adaptor.hklf_code == 5:
    f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_filtered.select(
      cctbx_adaptor.reflections.batch_numbers > 0)
  else:
    f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_merged
  f_obs = f_sq_obs.f_sq_as_f()
  f_obs.setup_binner(
    n_bins=n_bins
  )
  if (0 or verbose):
    f_obs.binner().show_summary()
  return statistics.cumulative_intensity_distribution(f_obs).xy_plot_info()

def sys_absent_intensity_distribution(reflections):
  f_sq_obs = reflections.f_sq_obs
  return statistics.sys_absent_intensity_distribution(f_sq_obs).xy_plot_info()